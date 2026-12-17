"""定义按需执行的精简指标行，不要求不存在的完整输入证明。

只保留结果身份、业务数值、单位及完成/质量状态。事件或片段通过parent_id关联，
不逐行重复配置、信号定义、时间对照或贡献；公开结果只接受当前扁平模型。
本模型只校验结果字段，不读取输入或执行指标计算。
"""

from ..core.moments import MOMENTS
from ..core.quantiles import SAMPLE_QUANTILES
from dataclasses import dataclass, field
import json
from math import isfinite

from ..core.types import QualityFlag as Q
from ..core.counts_v4 import COUNT_OPERATIONS, OBJECT_COUNTS
from ..core.validation import require_identifier, require_text
from ..timebase.conversion import require_int64_ns


@dataclass(frozen=True)
class SummaryCalculationRow:
    """一条精简指标；未知用None，不能把缺失转换为正常零。"""

    # 固定身份只用于关联本次结果，不代替原始输入哈希或逐条来源。
    sequence: int
    dataset_id: str
    entity_id: str
    session_id: str
    calculation_id: str
    # 算子及父范围给出业务含义；session没有父对象。
    operation: str
    scope: str
    parent_id: str | None
    # 数值与质量必须一起读取，None不等于有效零。
    value: int | float | None
    unit: str
    status: str
    reason: str
    quality: Q
    # 部分有效时的有效覆盖率0—1（FIX-RIGID-02/A1）；其余为None。只按名称传入，不改变原有位置参数。
    coverage: float | None = field(default=None, kw_only=True)

    def __post_init__(self):
        """核对身份、数值类型及状态，不补造来源或时间信息。

        参数: 无。返回: None。异常: TypeError/ValueError为字段或组合错误。
        """
        if type(self.sequence) is not int or self.sequence < 0:
            raise ValueError('Compact metric index must be a non-negative int')
        for name in ('dataset_id', 'entity_id', 'session_id', 'calculation_id'):
            require_identifier(getattr(self, name), 'summary.'+name)
        if type(self) is not SummaryHostedCalculationRow and self.operation not in ('integral', 'duration', 'min_time', 'max_time', 'time_weighted_mean',
                           'sample_minimum', 'sample_maximum', 'sample_mean', 'legacy_sum', *COUNT_OPERATIONS, *MOMENTS, *SAMPLE_QUANTILES):
            raise ValueError('Compact metrics do not support this operator')
        # 即使外部重新读取结果行，计数也必须是无量纲定宽整数，且对象归属整次会话。
        if self.operation in COUNT_OPERATIONS and (self.unit != '1' or self.value is not None
                and (type(self.value) is not int or not 0 <= self.value < 1 << 64)):
            raise ValueError('A count result needs unit 1 and a uint64 integer or None')
        if self.operation in OBJECT_COUNTS and self.scope != 'session':
            raise ValueError('An entity count result must belong to the session')
        if self.scope not in ('session', 'event', 'segment'):
            raise ValueError('Invalid compact metric scope')
        if self.scope == 'session':
            if self.parent_id is not None:
                raise ValueError('A session metric cannot have a parent event or window')
        else:
            require_text(self.parent_id, 'summary.parent_id')
        if self.value is not None and (type(self.value) not in (int, float)
                or type(self.value) is float and not isfinite(self.value)):
            raise ValueError('Compact metric value must be a finite number or None')
        require_text(self.unit, 'summary.unit')
        require_text(self.reason, 'summary.reason')
        if self.status not in ('complete', 'partial', 'indeterminate'):
            raise ValueError('Invalid compact metric status')
        if self.status == 'indeterminate' and self.value is not None:
            raise ValueError('An indeterminate metric cannot have a usable value')
        if not isinstance(self.quality, Q):
            raise TypeError('Compact metric quality must be a QualityFlag')
        # 覆盖率只说明“部分有效/有效数据不足”差多少，完整结果不带。
        if self.coverage is not None and (type(self.coverage) is not float or not 0.0 <= self.coverage <= 1.0
                                          or self.status == 'complete'):
            raise ValueError('Valid coverage must be a float from 0 to 1, used only for results that are not complete')


SUMMARY_FIELDS = ('sequence', 'dataset_id', 'entity_id', 'session_id', 'calculation_id', 'operation',
                  'scope', 'parent_id', 'value', 'unit', 'status', 'reason', 'quality')


@dataclass(frozen=True)
class SummaryHostedCalculationRow(SummaryCalculationRow):
    """宿主归约产生的纯数据行；读取版本和标识不允许动态执行插件。"""

    extension_version: str
    coverage_status: str | None = None

    def __post_init__(self):
        """验证固定行协议和清晰的宿主身份。参数: 无。返回: None。异常: 身份或覆盖状态错误。"""
        super().__post_init__()
        require_identifier(self.operation,'summary.hosted_operation')
        require_text(self.extension_version,'summary.extension_version')
        if self.coverage_status not in (None,'sufficient','indeterminate'):
            raise ValueError('Invalid host reduction coverage status')


@dataclass(frozen=True)
class SummaryCoverageCalculationRow(SummaryCalculationRow):
    """仅明确设置覆盖门槛时补一个判定，不重复输出时长、比例或输入明细。"""

    coverage_status: str

    def __post_init__(self):
        """保留数值政策与覆盖门槛两个不同事实。参数: 无。返回: None。异常: 非法判定。"""
        super().__post_init__()
        if self.coverage_status not in ('sufficient','indeterminate'):
            raise ValueError('Invalid coverage threshold status')


def _require_row_identity(row):
    """核精简事件和配对的公共身份。参数: 冻结行。返回: None。异常: 类型或字段错误。"""
    if type(row.sequence) is not int or row.sequence < 0:
        raise ValueError('Compact result index must be a non-negative int')
    for name in ('dataset_id','entity_id','session_id','rule_id'):
        require_identifier(getattr(row,name),'summary.'+name)
    if not isinstance(row.quality,Q):
        raise TypeError('Compact result quality must be a QualityFlag')


@dataclass(frozen=True)
class SummaryEventRow:
    """一条业务事件；开始、确认、结束各有不同含义，不含原帧或逐条来源副本。"""

    sequence: int
    dataset_id: str
    entity_id: str
    session_id: str
    rule_id: str
    event_id: str
    start_ns: int
    confirmed_ns: int
    end_ns: int | None
    status: str
    trigger: str
    quality: Q

    def __post_init__(self):
        """核实际业务端点，不能把未知结束填为零。参数: 无。返回: None。异常: 合同错误。"""
        _require_row_identity(self)
        require_text(self.event_id,'event_id')
        start=require_int64_ns(self.start_ns,'start_ns')
        confirmed=require_int64_ns(self.confirmed_ns,'confirmed_ns')
        if confirmed < start:
            raise ValueError('Confirmation cannot be earlier than the start')
        if self.status == 'point':
            if self.end_ns is not None or start != confirmed:
                raise ValueError('An instant event has no activity end time')
        elif self.status in ('closed','interrupted','truncated','timeout'):
            end=require_int64_ns(self.end_ns,'end_ns')
            if not start < end or confirmed > end:
                raise ValueError('Invalid order of activity end points')
        else:
            raise ValueError('Invalid compact event status')
        require_text(self.trigger,'trigger')


@dataclass(frozen=True)
class SummarySequenceRow:
    """一条配对结论，只关联既有事件ID并保存所选口径的延迟。"""

    sequence: int
    dataset_id: str
    entity_id: str
    session_id: str
    rule_id: str
    result_id: str
    request_id: str
    response_id: str | None
    decided_ns: int
    delay_ns: int | None
    status: str
    quality: Q

    def __post_init__(self):
        """核配对及未知结果，不逐行重复规则和事件。参数: 无。返回: None。异常: 合同错误。"""
        _require_row_identity(self)
        for name in ('result_id','request_id'):
            require_text(getattr(self,name),name)
        require_int64_ns(self.decided_ns,'decided_ns')
        if self.status == 'matched':
            require_text(self.response_id,'response_id')
            if require_int64_ns(self.delay_ns,'delay_ns') < 0:
                raise ValueError('Pair delay cannot be negative')
        elif self.status in ('no_response','indeterminate'):
            if self.response_id is not None or self.delay_ns is not None:
                raise ValueError('An unmatched result cannot have a response or delay')
            if self.status == 'indeterminate' and self.quality == Q.NONE:
                raise ValueError('An unknown pair must give a quality reason')
            if self.status == 'no_response' and self.quality != Q.NONE:
                raise ValueError('Missing data cannot be reported as a definite no response')
        else:
            raise ValueError('Invalid compact pair status')


@dataclass(frozen=True)
class SummarySegmentRow:
    """片段只输出实际边界、状态和父事件ID，不重复请求边界/原事件/来源。"""
    sequence: int
    dataset_id: str
    entity_id: str
    session_id: str
    window_id: str
    segment_id: str
    start_ns: int | None
    end_ns: int | None
    status: str
    parent_event_ids: tuple[str,...]
    quality: Q

    def __post_init__(self):
        """检查实际范围和必需父关联。参数: 无。返回: None。异常: 字段/组合错误。"""
        if type(self.sequence) is not int or self.sequence<0:
            raise ValueError('Window sequence must be a non-negative int')
        for name in ('dataset_id','entity_id','session_id','window_id'):
            require_identifier(getattr(self,name),name)
        require_text(self.segment_id,'segment_id')
        if not isinstance(self.quality,Q) or type(self.parent_event_ids) is not tuple or not self.parent_event_ids:
            raise TypeError('A window needs quality and a non-empty tuple of parent IDs')
        if len(set(self.parent_event_ids))!=len(self.parent_event_ids):
            raise ValueError('Window parent IDs cannot repeat')
        for parent in self.parent_event_ids:
            require_text(parent,'parent_event_id')
        if self.status=='empty':
            if self.start_ns is not None or self.end_ns is not None:
                raise ValueError('An empty window cannot have an actual range')
        elif self.status in ('complete','partial'):
            if require_int64_ns(self.start_ns)>=require_int64_ns(self.end_ns):
                raise ValueError('A window needs a positive actual range')
        else:
            raise ValueError('Invalid window status')


SUMMARY_EVENT_FIELDS = ('sequence','dataset_id','entity_id','session_id','rule_id','event_id',
    'start_ns','confirmed_ns','end_ns','status','trigger','quality')
SUMMARY_SEQUENCE_FIELDS = ('sequence','dataset_id','entity_id','session_id','rule_id','result_id',
    'request_id','response_id','decided_ns','delay_ns','status','quality')
SUMMARY_MODELS = {SummaryCalculationRow: ('calculations',SUMMARY_FIELDS,7),
    SummaryEventRow: ('events',SUMMARY_EVENT_FIELDS,8), SummarySequenceRow: ('sequences',SUMMARY_SEQUENCE_FIELDS,9)}
SUMMARY_MODELS[SummarySegmentRow]=('segments',('sequence','dataset_id','entity_id','session_id','window_id',
    'segment_id','start_ns','end_ns','status','parent_event_ids','quality'),11)
@dataclass(frozen=True)
class SummaryContributionRow:
    """一条明确请求的逐消息贡献；仅定位计算，不复制原帧或输入值。"""

    sequence: int
    dataset_id: str
    entity_id: str
    session_id: str
    calculation_id: str
    source: str
    original_sequence: int
    evaluation_index: int
    value: float | None
    reason: str
    quality: Q

    def __post_init__(self):
        """核定位及贡献/跳过互斥。参数: 无。返回: None。异常: 类型或字段错误。"""
        for name in ('sequence','original_sequence','evaluation_index'):
            if type(getattr(self,name)) is not int or getattr(self,name)<0:
                raise ValueError('Contribution location must be non-negative int values')
        for name in ('dataset_id','entity_id','session_id','calculation_id','source'):
            require_identifier(getattr(self,name),name)
        if not isinstance(self.quality,Q):
            raise TypeError('Contribution quality must be a QualityFlag')
        if self.value is None:
            if self.reason not in ('missing_input','condition_false','evaluation_error','nonfinite_input'):
                raise ValueError('A skipped contribution needs a reason')
        elif type(self.value) is not float or not isfinite(self.value) or self.reason!='contributed':
            raise ValueError('A valid contribution needs a finite float and the contributed status')


SUMMARY_MODELS[SummaryContributionRow]=('contributions',('sequence','dataset_id','entity_id','session_id',
    'calculation_id','source','original_sequence','evaluation_index','value','reason','quality'),12)
@dataclass(frozen=True)
class SummaryInputRow:
    """按请求保存一次所需输入；字段原值一份，不保存双时间表示或原帧副本。"""
    sequence: int
    dataset_id: str
    entity_id: str
    session_id: str
    source: str
    original_sequence: int
    time_ns: int | None
    record_type: str
    locator: str
    values_json: str
    quality: Q

    def __post_init__(self):
        """核定位与有限JSON标量，拒绝任意嵌套模型。参数: 无。返回: None。异常: 字段/格式错误。"""
        for name in ('sequence','original_sequence'):
            if type(getattr(self,name)) is not int or getattr(self,name)<0:raise ValueError('Trace index must be a non-negative int')
        for name in ('dataset_id','entity_id','session_id','source'):require_identifier(getattr(self,name),name)
        if self.time_ns is not None:require_int64_ns(self.time_ns)
        if self.record_type not in ('decoded_message','signal_sample','signal_clock') or not isinstance(self.quality,Q):
            raise ValueError('Invalid trace type or quality')
        require_text(self.locator,'trace.locator')
        if type(self.values_json) is not str:raise TypeError('Trace values must be JSON text')
        values=json.loads(self.values_json)
        if type(values) is not dict:raise ValueError('Trace values must be an object of fields')
        for name,value in values.items():
            require_text(name,'trace.field')
            if type(value) is dict:
                if set(value)!= {'nonfinite'} or value['nonfinite'] not in ('nan','inf','-inf'):
                    raise ValueError('A trace only allows explicit non-finite labels')
            elif value is not None and (type(value) not in (str,int,float,bool)
                    or type(value) is float and not isfinite(value)):
                raise ValueError('Trace fields must be finite scalars or explicit non-finite labels')


SUMMARY_MODELS[SummaryInputRow]=('input_trace',('sequence','dataset_id','entity_id','session_id',
    'source','original_sequence','time_ns','record_type','locator','values_json','quality'),13)
@dataclass(frozen=True)
class SummarySelectionRow:
    """一条真实更新的选择结果；保业务值及三值选择，不重复输入证明。"""
    sequence: int
    dataset_id: str
    entity_id: str
    session_id: str
    calculation_id: str
    scope: str
    parent_id: str | None
    time_ns: int
    value: int | float | bool | str | None
    dtype: str
    unit: str
    valid: bool
    selection: str
    quality: Q

    def __post_init__(self):
        """核选择行身份和值类型。参数: 无。返回: None。异常: 类型/结构错误。"""
        if type(self.sequence) is not int or self.sequence<0:raise ValueError('Selection index must be a non-negative int')
        for name in ('dataset_id','entity_id','session_id','calculation_id'):require_identifier(getattr(self,name),name)
        if self.scope not in ('session','event','segment'):raise ValueError('Invalid selection scope')
        if self.scope=='session':
            if self.parent_id is not None:raise ValueError('A session selection cannot have a parent')
        else:require_text(self.parent_id,'selection.parent_id')
        require_int64_ns(self.time_ns);require_text(self.unit,'selection.unit')
        kinds={'float64':float,'int64':int,'uint64':int,'bool':bool,'enum':str}
        if self.dtype not in kinds or type(self.valid) is not bool or not isinstance(self.quality,Q):
            raise TypeError('Invalid selection type, validity or quality')
        if self.selection not in ('true','unknown') or self.selection=='unknown' and self.quality==Q.NONE:
            raise ValueError('A selection only supports TRUE, or UNKNOWN with a quality reason')
        if self.valid:
            if type(self.value) is not kinds[self.dtype] or type(self.value) is float and not isfinite(self.value):
                raise ValueError('Selected valid value does not match the dtype')
            if self.dtype=='int64' and not -(1<<63)<=self.value<(1<<63) or self.dtype=='uint64' and not 0<=self.value<(1<<64):
                raise ValueError('Selected integer is out of the dtype range')
        elif self.value is not None or self.quality==Q.NONE:
            raise ValueError('An invalid selected value must be empty and keep its quality reason')


SUMMARY_MODELS[SummarySelectionRow]=('selections',('sequence','dataset_id','entity_id','session_id','calculation_id',
    'scope','parent_id','time_ns','value','dtype','unit','valid','selection','quality'),14)
from .aggregation_row import SummaryAggregationRow, AGGREGATION_FIELDS
SUMMARY_MODELS[SummaryAggregationRow] = ('aggregations',AGGREGATION_FIELDS,15)
SUMMARY_COLUMNS = {table: names for table,names,_ in SUMMARY_MODELS.values()}
SUMMARY_MODELS[SummaryCoverageCalculationRow] = ('calculations',SUMMARY_FIELDS+('coverage_status',),10)
SUMMARY_MODELS[SummaryHostedCalculationRow] = ('calculations',SUMMARY_FIELDS+('extension_version','coverage_status'),16)


# 带有效覆盖率的计算行使用另一组版本号（FIX-RIGID-02/A1）：字段在原版本后追加coverage；不带覆盖率的行版本不变，
# 全部完整的结果输出与此前逐字节相同。
COVERAGE_VERSIONS = {SummaryCalculationRow: 17, SummaryCoverageCalculationRow: 18, SummaryHostedCalculationRow: 19}


def row_layout(row):
    """取得一行实际使用的表名、字段与版本。参数: 已登记的结果行。返回: (表名, 字段tuple, 版本)。
    异常: KeyError为未登记类型。带覆盖率的计算行在原字段后追加coverage并使用COVERAGE_VERSIONS的版本。"""
    table, names, version = SUMMARY_MODELS[type(row)]
    if type(row) in COVERAGE_VERSIONS and row.coverage is not None:
        return table, names + ('coverage',), COVERAGE_VERSIONS[type(row)]
    return table, names, version


def summary_fields(row):
    """转换必要平坦字段，CSV和JSONL共用，不附另一份row_json。

    参数: SummaryCalculationRow。返回: 固定字段dict。异常: TypeError为错误根类型。
    """
    try:
        if type(row) not in SUMMARY_MODELS:
            raise TypeError('Compact fields need a SummaryCalculationRow')
        result = {name: getattr(row, name) for name in row_layout(row)[1]}
        result['quality'] = int(row.quality)
        return result
    finally:
        row = None
