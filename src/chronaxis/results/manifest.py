"""定义结果清单中的运行事实和已发布输出身份。

输入为执行侧明确提供的时间/身份/后端，输出为冻结元数据模型。
不会推断CAN、DBC或同步关系；软件/Python版本、资源统计和输出由结果层补齐。
调用者须提供真实信息，模型校验不能证明真实日志已经验收。
"""

# 清单字段冻结；带时区时间及int64会话边界与核心协议一致。
from dataclasses import dataclass, asdict, field, fields
from datetime import datetime
from math import isfinite, isnan
from pathlib import Path
from sys import getsizeof
from .._version import software_version
from ..core.validation import require_text, require_identifier
from ..core.models import Interval
from ..core.binding import SignalDefinition
from ..core.types import QualityFlag
from .binding_metadata import PresetBindingMetadata, PresetRoleMetadata
from .can_metadata import CANSourceMetadata, CANUnitCheck, CANFrameFormatNotice
from .text_can_metadata import TextCANSourceMetadata
from .threshold_metadata import ThresholdDurationMetadata,SummaryThresholdDuration
from .input_diagnostics import InputDiagnostic
from .analysis_outcome import AnalysisOutcome, RuleOutcome
from ..legacy.records import LegacyCANField


@dataclass(frozen=True)
class RunMetadata:
    """保存运行身份、实际后端、时间解释、会话边界与兼容限制。

    started_at须含时区；session_boundaries为(session_id,start_ns,end_ns)tuple。
    映射/DBC/依赖事实未涉及时使用空tuple，不能把空值当成验证通过。
    字段只保存明确输入；新层资源/输出/结束时间由实际执行结果补充。
    signal_bindings保本次实际定义，preset_bindings保最终角色；可选语义仍是声明，
    角色契约通过也不表示物理事实已测量。can_sources保存同次真实CAN读取/暂存/
    单位核对的结构化事实；text_can_sources保存新文本解析/DBC/观测事实。
    未提供的详细事实不作为当前运行的验证证明。
    process_count与worker_process_count是实际执行事实：前者是生效上限，后者是实际启动数，
    二者不能由计划身份推出（运行时覆盖不改变plan_hash）。
    """

    run_id: str
    input_identity: str | None
    plan_hash: str
    backend: str
    config_version: int
    source_time_interpretation: str
    session_boundaries: tuple[tuple[str, int, int], ...]
    started_at: str
    mapping_hashes: tuple[str, ...] = ()
    dbc_hashes: tuple[str, ...] = ()
    parsing_policy: str = 'decoded-results'
    dependency_versions: tuple[tuple[str, str], ...] = ()
    limitations: tuple[str, ...] = ()
    software_version: str = field(default_factory=software_version)  # 构造本次元数据时读取版本；显式历史值保持。
    device_label: str = 'pending'
    signal_bindings: tuple[SignalDefinition, ...] = ()  # 本次实际完整定义，不含样本或输入行。
    preset_bindings: tuple[PresetBindingMetadata, ...] = ()  # 原预设种类及最终角色。
    can_sources: tuple[CANSourceMetadata, ...] = ()  # 同次实际CAN read事实，不含样本或伪造DBC哈希。
    session_ids: tuple[str, ...] = ()  # 无时间请求仍明确会话身份，绝不伪造边界。
    text_can_sources: tuple[TextCANSourceMetadata,...] = ()  # 新文本入口同次DBC/解析/观测事实。
    threshold_durations: tuple[SummaryThresholdDuration, ...] = ()  # 仅显式阈值预设的同次状态累计。
    detailed_diagnostics: bool = False  # 按显式请求输出额外质量明细和摘要。
    retain_work: bool = False  # 显式现场留存请求，不默认保留工作文件。
    input_diagnostics: tuple[InputDiagnostic,...] = ()  # 仅按请求记录同次所需输入范围。
    trace_requested: bool = False  # input_trace表独立于贡献和哈希。
    integrity_diagnostics: bool = False  # 摘要独立于逐条追溯。
    frame_format_notices: tuple[tuple[str, CANFrameFormatNotice], ...] = ()  # 同次已核差异始终提示，独立于可选诊断。

    analysis_outcome: AnalysisOutcome | None = None  # 同次推进的轻量业务结果概况，非逐条追溯。
    aggregation_definitions: tuple = ()  # 本次组级总体、单位及排除政策，每项只登记一次。
    process_count: int = 1  # 本次生效的文件工作进程上限，已计入命令行或Python调用的覆盖。
    worker_process_count: int = 0  # 实际启动并完成读取或计算的文件工作进程数；0表示全部在主进程内完成。
    selection_origins: tuple[tuple[str, str], ...] = ()  # 被事件计算引用的持续条件规则及实际统计起点onset/confirmed。
    file_merge_notes: tuple[str, ...] = ()  # ASC分卷对齐、move_to_follow平移的说明与警告（VOLUME-JOIN-01），有内容时始终输出。
    # 每条跳转规则（transition）一项：(规则名, 跳转时刻晚于事件开始的纳秒数, 结果是否为一段, 是否检测掉线, 最后一次更新早于跳转时刻的纳秒数或None)；没有跳转规则时为空元组。写入清单时成为规则名到这些时间差的对象。
    transition_times: tuple[tuple[str, int, bool, bool, int | None], ...] = ()
    time_condition_notes: tuple[str, ...] = ()  # 规则条件里每个时间比较实际换算到的分析时间（TIME-COND-01），英文，每个比较一行；没有时间比较时为空元组，有内容时始终输出。
    frame_edits: tuple[dict, ...] = ()  # 原帧导出里每条改写一项（CAN-TOOLS-03）：edit（第几条）、where、text、when、frames（hit、changed、unchanged、other_branch、not_only_if、too_short、overridden、first_ns、last_ns；按取值表、波形取值或相加相乘时另有与转换记录相同的几项，如outside_table、clamped、max_rounding、written）及可选table（取值文件）、note；没有改写时为空元组，有内容时始终输出。
    frame_protection: tuple[dict, ...] = ()  # 打开计数器与校验码校正时每个报文一项（CAN-TOOLS-03/C3）：protection（第几项）、where、text、message、algorithm、frames（frames、renumbered、recalculated、short、checked、mismatched、counted、gaps）与warning（原文件里不符的帧超过一半时的提醒，否则为None）；没打开校正时为空元组，有内容时始终输出。
    event_report: object = None  # 请求了事件报告时写报告所需的事实（输入文件的时间范围与规则说明）；没有请求时为None。只供写报告用，不写进清单JSON。

    def __post_init__(self) -> None:
        """验证清单文本与明确会话范围，不访问外部输入。

        参数: 无。返回: None。异常: TypeError/ValueError为结构或事实格式错误。
        """
        if self.analysis_outcome is not None and type(self.analysis_outcome) is not AnalysisOutcome:
            raise TypeError('The analysis outcome must be an AnalysisOutcome or None')
        if self.aggregation_definitions:
            from ..planning.aggregations import AggregationPlan
            if type(self.aggregation_definitions) is not tuple or any(type(a) is not AggregationPlan for a in self.aggregation_definitions):
                raise TypeError('The aggregation manifest needs frozen aggregation definitions')
        # 必填文本不能用空字符串表示已经取得的运行身份。
        for name in ('run_id', 'plan_hash', 'source_time_interpretation',
                     'parsing_policy', 'software_version', 'device_label'):
            require_text(getattr(self, name), name)
        # 进程数只接受原生整数；实际启动数不能超过生效上限，避免清单声称不存在的并行。
        if (type(self.process_count) is not int or self.process_count < 1
                or type(self.worker_process_count) is not int
                or not 0 <= self.worker_process_count <= self.process_count):
            raise ValueError('Manifest process count needs a positive integer limit, with the started count between 0 and the limit')
        # 统计起点只记录onset/confirmed两种事实，同一规则只能有一项。
        if (type(self.selection_origins) is not tuple
                or any(type(item) is not tuple or len(item) != 2 or type(item[0]) is not str or not item[0]
                       or item[1] not in ('onset', 'confirmed') for item in self.selection_origins)
                or len({item[0] for item in self.selection_origins}) != len(self.selection_origins)):
            raise ValueError('Statistics start entries must be unique (rule, onset/confirmed) tuples')
        from .event_report import EventReportFacts
        if self.event_report is not None and type(self.event_report) is not EventReportFacts:
            raise TypeError('The event report facts must be an EventReportFacts')
        # 跳转规则的时间差：规则名唯一；两个纳秒数为非负整数，最后一项只在检测掉线的规则上可以有值。
        if (type(self.transition_times) is not tuple
                or any(type(item) is not tuple or len(item) != 5 or type(item[0]) is not str or not item[0]
                       or type(item[1]) is not int or item[1] < 0 or type(item[2]) is not bool or type(item[3]) is not bool
                       or item[4] is not None and (type(item[4]) is not int or item[4] <= 0 or not item[3])
                       for item in self.transition_times)
                or len({item[0] for item in self.transition_times}) != len(self.transition_times)):
            raise ValueError('Transition time entries must be unique (rule, jump offset, span flag, lost flag, last update gap) tuples')
        if self.backend not in ('reference', 'numpy') or type(self.config_version) is not int or self.config_version != 4:
            raise ValueError('The result manifest needs the real reference/numpy backend and config version 4')
        if (self.input_identity is not None):
            require_text(self.input_identity, 'input_identity')
        if type(self.detailed_diagnostics) is not bool or type(self.retain_work) is not bool:
            raise TypeError('Diagnostics and keep-work-files switches must be bool')
        if type(self.trace_requested) is not bool or type(self.integrity_diagnostics) is not bool:
            raise TypeError('The input diagnostics switch must be bool')
        if (type(self.input_diagnostics) is not tuple
                or any(type(item) is not InputDiagnostic for item in self.input_diagnostics)):
            raise TypeError('Input diagnostics must be a tuple of InputDiagnostic')
        if self.input_diagnostics and not (self.trace_requested or self.integrity_diagnostics):
            raise ValueError('Input diagnostics cannot be attached when they were not requested')
        if type(self.file_merge_notes) is not tuple or any(type(item) is not str or not item for item in self.file_merge_notes):
            raise TypeError('File order notes must be a tuple of non-empty strings')
        if type(self.time_condition_notes) is not tuple or any(type(item) is not str or not item for item in self.time_condition_notes):
            raise TypeError('Time condition notes must be a tuple of non-empty strings')
        if type(self.frame_edits) is not tuple or any(type(item) is not dict for item in self.frame_edits):
            raise TypeError('Frame edit counts must be a tuple of dicts')
        if type(self.frame_protection) is not tuple or any(type(item) is not dict for item in self.frame_protection):
            raise TypeError('Counter and checksum counts must be a tuple of dicts')
        if (type(self.frame_format_notices) is not tuple or any(type(pair) is not tuple or len(pair) != 2
                or type(pair[1]) is not CANFrameFormatNotice for pair in self.frame_format_notices)):
            raise TypeError('Frame format notes must be tuples of a source and a CANFrameFormatNotice')
        for source, notice in self.frame_format_notices:
            require_identifier(source, 'frame_format.source')
        if len({(source, notice.alias) for source, notice in self.frame_format_notices}) != len(self.frame_format_notices):
            raise ValueError('Frame format notes for signals of one source cannot repeat')
        require_text(self.started_at, 'started_at')
        if datetime.fromisoformat(self.started_at).utcoffset() is None:
            raise ValueError('started_at must have a time zone')
        # 会话边界只验证半开范围，空会话允许start=end；不自动联合或平移。
        if type(self.session_boundaries) is not tuple:
            raise TypeError('session_boundaries must be a tuple')
        for boundary in self.session_boundaries:
            if type(boundary) is not tuple or len(boundary) != 3:
                raise TypeError('A session boundary must be (session_id, start, end)')
            require_identifier(boundary[0], 'session_id')
            # 清单直接JSON序列化，固定原生整数，bool及NumPy容器不能偷偷换类型。
            if type(boundary[1]) is not int or type(boundary[2]) is not int:
                raise TypeError('Manifest session boundaries must be int nanoseconds')
            Interval(boundary[1], boundary[2])
        for values in (self.mapping_hashes, self.dbc_hashes, self.limitations):
            if type(values) is not tuple or any(type(value) is not str or not value for value in values):
                raise TypeError('Manifest mappings and limits must be tuples of non-empty text')
        if type(self.dependency_versions) is not tuple or any(type(item) is not tuple or len(item) != 2
                or any(type(value) is not str or not value for value in item) for item in self.dependency_versions):
            raise TypeError('Dependency versions must be (name, version) tuples')

        # 新快照只接不可变定义和有限角色记录，拒绝自由字典或原样本模型。
        if (type(self.signal_bindings) is not tuple
                or any(type(item) is not SignalDefinition for item in self.signal_bindings)
                or type(self.preset_bindings) is not tuple
                or any(type(item) is not PresetBindingMetadata for item in self.preset_bindings)):
            raise TypeError('Run bindings must be tuples of SignalDefinition and PresetBindingMetadata')
        names = {item.name for item in self.signal_bindings}
        if len(names) != len(self.signal_bindings):
            raise ValueError('Run bindings cannot repeat an alias')
        if len({item.preset_id for item in self.preset_bindings}) != len(self.preset_bindings):
            raise ValueError('Run bindings cannot repeat a preset ID')
        if any(role.alias not in names for preset in self.preset_bindings for role in preset.roles):
            raise ValueError('Final preset roles must refer to signal aliases in this manifest')
        if (type(self.threshold_durations) is not tuple
                or any(type(item) is not (SummaryThresholdDuration)
                       for item in self.threshold_durations)):
            raise TypeError('Threshold summaries must be a tuple of ThresholdDurationMetadata')
        preset_ids = {item.preset_id for item in self.preset_bindings if item.preset_type == 'threshold_excursion'}
        if (len({item.preset_id for item in self.threshold_durations}) != len(self.threshold_durations)
                or any((item.rule_id != item.preset_id + '_activity')
                       for item in self.threshold_durations)):
            raise ValueError('Threshold summaries must match the presets and generated rules of this run, without duplicates')
        if type(self.session_ids) is not tuple or len(set(self.session_ids)) != len(self.session_ids):
            raise TypeError('Independent session identities must be a tuple without duplicates')
        for session_id in self.session_ids:
            require_identifier(session_id, 'session_id')
        # CAN仅接受登记冻结模型；会话、来源和单位事实必须关联本次原绑定，不能借旧任务别名。
        if type(self.text_can_sources) is not tuple or any(type(item) is not TextCANSourceMetadata for item in self.text_can_sources):
            raise TypeError('The text CAN manifest needs a tuple of TextCANSourceMetadata')
        if len({item.source for item in self.text_can_sources})!=len(self.text_can_sources):
            raise ValueError('Duplicate source in the text CAN manifest')
        for source in self.text_can_sources:
            if source.session_id not in ({b[0] for b in self.session_boundaries}|set(self.session_ids)):
                raise ValueError('Wrong session in the text CAN manifest')
            expected={s.name:s.input_unit for s in self.signal_bindings if s.source==source.source}
            if {c.alias:c.input_unit for c in source.unit_checks}!=expected or len(source.unit_checks)!=len(expected):
                raise ValueError('The text CAN unit list must cover the real bindings')
        if type(self.can_sources) is not tuple or any(type(item) is not CANSourceMetadata for item in self.can_sources):
            raise TypeError('The CAN run manifest needs a tuple of CANSourceMetadata')
        if len({item.source for item in self.can_sources}) != len(self.can_sources):
            raise ValueError('Duplicate source in the CAN run manifest')
        # 空默认不为旧运行再构造来源/单位索引，实际CAN存在时才核本次对应关系。
        if self.can_sources:
            sessions = {boundary[0] for boundary in self.session_boundaries} | set(self.session_ids)
            definitions = {item.name: item for item in self.signal_bindings}
            for source in self.can_sources:
                if source.session_id not in sessions:
                    raise ValueError('A CAN run manifest session is not in this run\'s session_boundaries')
                expected = {name for name, definition in definitions.items() if definition.source == source.source}
                if {check.alias for check in source.unit_checks} != expected:
                    raise ValueError('The CAN unit list must cover exactly the aliases bound from this source in this run')
                for check in source.unit_checks:
                    definition = definitions.get(check.alias)
                    if (definition is None or definition.source != source.source
                            or definition.input_unit != check.input_unit):
                        raise ValueError('CAN unit check alias, source or input_unit differs from this run\'s declaration')
                    if source.decode_scope == 'requested':
                        # requested可服务普通/混合/导出计划；只核实际需求，不由结果模式猜范围。
                        # 仍要求原完整CAN定位和通道吻合，固定ID必须覆盖每个实际所需字段。
                        # 实际需要CAN字段才导入来源包，保持纯预算/旧默认元数据的轻量导入。
                        from ..sources.can_spec import can_field_from_key
                        selected_field = can_field_from_key(definition.field)
                        if (selected_field.channel != source.channel
                                or selected_field.frame_id not in source.decode_frame_ids):
                            raise ValueError('The requested fixed decode set must cover the fields bound in this run and their source channels')
                for notice in source.frame_format_notices:
                    # 提示必须满足本次信号定位；省略的帧型允许由同次实际读取补齐。
                    from ..sources.can_spec import can_field_from_key
                    definition = definitions.get(notice.alias)
                    field = None if definition is None else can_field_from_key(definition.field)
                    if (definition is None or definition.source != source.source
                            or (field.channel,field.frame_id,field.signal)!=(notice.channel,notice.frame_id,notice.signal)
                            or field.is_extended is not None and field.is_extended!=notice.is_extended
                            or field.is_fd is not None and field.is_fd!=notice.requested_is_fd):
                        raise ValueError('A CAN frame format note must match the full location of a signal in this run')

    def estimated_bytes(self) -> int:
        """在asdict/JSON复制前估算元数据与其临时对象开销。

        参数: 无。返回: 保守bytes估算。异常: 无，类型已经校验。
        """
        # 文本/tuple结构只读遍历，转换副本成本以16倍和固定余量保守覆盖。
        # 空默认新字段不增加旧金额；非空定义/角色/CAN事实在asdict复制前递归覆盖。
        # 两个进程数是固定大小的小整数，由固定余量覆盖，不增加已有清单的预约。
        return 8192 + 16 * sum(_metadata_size(getattr(self, field.name)) + 256 for field in fields(self)
            if field.name not in ('process_count', 'worker_process_count') and (field.name not in ('signal_bindings', 'preset_bindings', 'can_sources', 'session_ids','text_can_sources','threshold_durations','detailed_diagnostics','retain_work','input_diagnostics','trace_requested','integrity_diagnostics','frame_format_notices','analysis_outcome','aggregation_definitions','selection_origins','file_merge_notes','transition_times','time_condition_notes','frame_edits','frame_protection','event_report')
            or getattr(self, field.name)))

    def _transition_times(self) -> dict:
        """把跳转规则的时间差写成按规则名索引的JSON对象。

        参数: 无。返回: {规则名: {jump_after_start_ns: 跳转时刻晚于事件开始的纳秒数}}；检测掉线的规则另有
            last_update_before_jump_ns（最后一次更新早于跳转时刻的纳秒数，本次没有发生掉线时为null）。
        异常: 无，字段已在构造时校验。
        """
        return {rule: dict({'jump_after_start_ns': jump}, **({'last_update_before_jump_ns': gap} if lost else {}))
                for rule, jump, _, lost, gap in self.transition_times}

    def to_dict(self) -> dict:
        """返回独立JSON兼容元数据，调用侧必须先预留estimated_bytes。

        参数: 无。
        返回: 独立JSON兼容dict。detailed_diagnostics=False时仅输出运行身份、
            后端、配置版本、时间解释、运行设置及适用的边界/限制/请求诊断；
            signal_bindings、preset_bindings、can_sources等即使非空也不输出。
            detailed_diagnostics=True才展开详细模型；空的可选明细继续按分支省略。
            模型持有字段不等于默认序列化一定包含该键。
        异常: 无预期异常；调用方须在复制前承担estimated_bytes预算。
        """
        if (not self.detailed_diagnostics):
            # 从生成处只复制必要运行信息，不先展开完整绑定/来源后再隐藏。
            result = {name: getattr(self, name) for name in ('run_id', 'plan_hash', 'backend',
                'config_version', 'started_at', 'device_label', 'software_version',
                'source_time_interpretation', 'parsing_policy', 'process_count', 'worker_process_count',
                'retain_work', 'detailed_diagnostics')}
            for name in ('input_identity', 'session_boundaries', 'session_ids', 'limitations', 'dependency_versions'):
                if getattr(self, name):
                    result[name] = getattr(self, name)
            if self.threshold_durations:
                result['threshold_durations']=tuple(item.to_dict() for item in self.threshold_durations)
            if self.trace_requested or self.integrity_diagnostics:
                result['diagnostics']={'trace':self.trace_requested,'integrity':self.integrity_diagnostics}
                result['input_diagnostics']=[item.to_dict() for item in self.input_diagnostics]
            if self.frame_format_notices:
                result['frame_format_notices']=[dict(source=source, **asdict(notice)) for source, notice in self.frame_format_notices]
            if self.analysis_outcome is not None:
                result['analysis_outcome']=self.analysis_outcome.to_dict()
            if self.aggregation_definitions:
                result['aggregation_definitions']=[asdict(a) for a in self.aggregation_definitions]
            if self.selection_origins:
                result['selection_origins']=dict(self.selection_origins)
            if self.file_merge_notes:
                result['file_merge_notes']=list(self.file_merge_notes)
            if self.transition_times:
                result['transition_times']=self._transition_times()
            if self.time_condition_notes:
                result['time_condition_notes']=list(self.time_condition_notes)
            if self.frame_edits:
                result['frame_edits']=[dict(item) for item in self.frame_edits]
            if self.frame_protection:
                result['frame_protection']=[dict(item) for item in self.frame_protection]
            return result
        result = asdict(self)
        if self.selection_origins:
            result['selection_origins']=dict(self.selection_origins)
        else:
            result.pop('selection_origins')
        if not self.aggregation_definitions:
            result.pop('aggregation_definitions')
        if self.file_merge_notes:
            result['file_merge_notes'] = list(self.file_merge_notes)
        else:
            result.pop('file_merge_notes')
        if self.transition_times:
            result['transition_times'] = self._transition_times()
        else:
            result.pop('transition_times')
        if self.time_condition_notes:
            result['time_condition_notes'] = list(self.time_condition_notes)
        else:
            result.pop('time_condition_notes')
        if self.frame_edits:
            result['frame_edits'] = [dict(item) for item in self.frame_edits]
        else:
            result.pop('frame_edits')
        if self.frame_protection:
            result['frame_protection'] = [dict(item) for item in self.frame_protection]
        else:
            result.pop('frame_protection')
        # 事件报告的事实只供写报告用；报告文件本身已列在输出文件里。
        result.pop('event_report')
        if self.analysis_outcome is None:
            result.pop('analysis_outcome')
        else:
            result['analysis_outcome']=self.analysis_outcome.to_dict()
        if self.frame_format_notices:
            result['frame_format_notices']=[dict(source=source, **asdict(notice)) for source, notice in self.frame_format_notices]
        else:
            result.pop('frame_format_notices')
        if self.input_identity is None:
            result.pop('input_identity')  # 未计算的全量输入摘要不以占位文字冒充。
        if self.threshold_durations:
            result['threshold_durations'] = tuple(item.to_dict() for item in self.threshold_durations)
        else:
            result.pop('threshold_durations')
        if not self.text_can_sources:
            result.pop('text_can_sources')
        if not self.session_ids:
            result.pop('session_ids')
        # 只有实际存在的详细事实才展开对应字段。
        if self.signal_bindings:
            for row, definition in zip(result['signal_bindings'], self.signal_bindings):
                # dtype转明确文本；无效值里的非有限诊断用既有显式标签，不输出裸NaN。
                row['dtype'] = definition.dtype.value
                row['invalid_values'] = tuple({'diagnostic_float': 'nan' if isnan(value) else
                    'inf' if value > 0 else '-inf'} if type(value) is float and not isfinite(value) else value
                    for value in definition.invalid_values)
                row['semantic_status'] = 'not_provided' if definition.semantic_id is None else 'declared'
                # 原基础策略拒绝全部非零质量位；声明名称不代表物理语义已核实。
                row['quality_policy'] = {'mode': 'reject_nonzero',
                    'forbidden_flags': tuple(flag.name for flag in QualityFlag),
                    'forbidden_mask': sum(int(flag) for flag in QualityFlag)}
        else:
            result.pop('signal_bindings')
        if not self.preset_bindings:
            result.pop('preset_bindings')
        if not self.can_sources:
            result.pop('can_sources')
        else:
            # 仅实际差异增加提示；原无差异CAN清单的键和值完全保持。
            for row, source in zip(result['can_sources'], self.can_sources):
                if not source.frame_format_notices:
                    row.pop('frame_format_notices')
                if source.input_check == 'full' and source.check_policy_version is None:
                    for key in ('input_check', 'time_scope', 'check_policy_version', 'retained_record_count',
                                'full_check_count', 'selected_first_ns', 'selected_last_ns'):
                        row.pop(key)
                if source.decode_scope == 'all':
                    # 新默认字段既不改变旧JSON，也不增加旧估算费用。
                    row.pop('decode_scope')
                    row.pop('decode_frame_ids')
                if source.decoded_values_policy == 'all_values-v1':
                    # 兼容旧all与旧requested全字段事实，默认值不改变清单键或费用。
                    row.pop('decoded_values_policy')
        return result


def _metadata_size(value) -> int:
    """统计已校验元数据树的基础对象大小，不产生转换树。

    参数: value为元数据字段。返回: 基础bytes估算。异常: 无。
    """
    # 仅遍历已验证的有限模型，不泛化为raw_config或任意dataclass序列化。
    from ..planning.aggregations import AggregationPlan
    if type(value) is AggregationPlan:
        return getsizeof(value)+sum(_metadata_size(getattr(value,key)) for key in value.__dataclass_fields__)
    if type(value) in (SignalDefinition, PresetBindingMetadata, PresetRoleMetadata,
                      CANSourceMetadata, CANUnitCheck, CANFrameFormatNotice,TextCANSourceMetadata,InputDiagnostic,
                      AnalysisOutcome, RuleOutcome):
        return getsizeof(value) + sum(_metadata_size(getattr(value, field.name)) + 32 for field in fields(value)
            if type(value) is not CANSourceMetadata or (
                (field.name != 'frame_format_notices' or value.frame_format_notices)
                and (field.name not in ('decode_scope', 'decode_frame_ids') or value.decode_scope != 'all')
                and (field.name != 'decoded_values_policy' or value.decoded_values_policy != 'all_values-v1')
                and (field.name not in ('input_check', 'time_scope', 'check_policy_version',
                    'retained_record_count', 'full_check_count', 'selected_first_ns', 'selected_last_ns')
                    or value.check_policy_version is not None or value.input_check != 'full')))

    if type(value) is tuple:
        return getsizeof(value) + sum(_metadata_size(item) + 32 for item in value)
    return getsizeof(value)


@dataclass(frozen=True)
class OutputManifest:
    """保存成功发布目录、清单和固定白名单表行数；legacy只在启用时出现。

    html_report是给人看的HTML报告（HTML-REPORT-01）；没有写时为None。它不在output_files里，读结果的程序不必跳过它。
    """

    run_id: str
    output_dir: Path
    manifest_path: Path
    output_files: tuple[Path, ...]
    row_counts: tuple[tuple[str, int], ...]
    status: str = 'completed'
    html_report: 'Path | None' = None  # 给人看的HTML报告“run_report_<时间后缀>.html”的路径，时间后缀与清单相同；没有写报告时为None。它不在output_files里。

    def __post_init__(self) -> None:
        """校验返回清单身份，不凭构造调用证明目录已发布。

        参数: 无。返回: None。异常: TypeError/ValueError为字段错误。
        """
        require_text(self.run_id, 'run_id')
        if self.status != 'completed' or not isinstance(self.output_dir, Path) or not isinstance(self.manifest_path, Path):
            raise ValueError('OutputManifest needs completed and a Path')
        if type(self.output_files) is not tuple or any(not isinstance(path, Path) for path in self.output_files):
            raise TypeError('Output paths must be a tuple of Path')
        if self.html_report is not None and not isinstance(self.html_report, Path):
            raise TypeError('The HTML report must be a Path, or None when no report was written')
        if type(self.row_counts) is not tuple or any(type(item) is not tuple or len(item) != 2
                or item[0] not in ('events', 'segments', 'calculations', 'message_calculations', 'legacy_contributions', 'sequences','contributions','input_trace','selections','aggregations')
                or type(item[1]) is not int or item[1] < 0 for item in self.row_counts):
            raise ValueError('Output row counts need known tables and non-negative int values')


@dataclass(frozen=True)
class ExportManifest:
    """独立信号或原帧导出的实际输出路径；调用者无需猜测时间文件名。"""

    output_dir: Path
    manifest_path: Path
    output_files: tuple[Path, ...]

    def __post_init__(self):
        """核对实际路径类型和所属目录。参数: 无。返回: None。异常: 类型或路径错，不访问文件。"""
        if not isinstance(self.output_dir, Path) or not isinstance(self.manifest_path, Path):
            raise TypeError('The export folder and manifest must be Path')
        if type(self.output_files) is not tuple or any(not isinstance(p, Path) for p in self.output_files):
            raise TypeError('Export files must be a tuple of Path')
        if any(p.parent != self.output_dir for p in (self.manifest_path, *self.output_files)):
            raise ValueError('Export paths must be inside this run\'s output folder')
