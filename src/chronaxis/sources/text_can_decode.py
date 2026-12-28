"""按需解码新ASC/CSV原帧，并接到既有数值归一化核心。

CANTextDecodeRead消费显式CANTextSpec与本次需要的SignalDefinition，逐个交付
DecodedCANRecord；未知ID、未选中和非数据帧仍保原记录，仅所需帧调用cantools。
DBC沿用decode_choices=False/allow_truncated=True参数，但新入口先严格核已选帧长度；
已定义报文解码失败直接定位，不冒充未知ID。pack_text_records输出既有SignalSeries。
完整读取核对全部原帧时间；按需ASC仅核所需通道/ID的连续顺序，并同次统计来源范围。
文件不重读；DBC加载和临时对象先付预算。
解析文件逐个关闭，失败/取消保原错误及必要恢复owner；纯BLF串行复用显式解码政策。
"""

from dataclasses import dataclass
from decimal import Decimal
import os
from hashlib import file_digest
from pathlib import Path

from ..dbc_loading import load_dbc_file
from .bit_fields import is_bit_field

from ..core.binding import SignalDefinition
from ..core.validation import require_identifier
from ..execution.history import _metadata_bytes
from ..legacy.records import field_to_dict
from ..legacy.decode_policy import check_decode_length, decode_serial_frame
from ..legacy.worker import _field_metadata
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from .asc import ASCSpec, ASCRead
from .file_boundaries import boundary_message
from .frame_kinds import frame_kind
from .blf import BLFSpec, BLFRead, _UntimedBLFRecord
from .mdf import MDFRead, MDFSpec
from .raw_csv import CANCSVRead
from .raw_can import RawCANRecord, CANTextError
from .can_spec import can_field_from_key
from .models import freeze_metadata
from .packing import pack_decoded
from .text_can_ref import CANTextSourceRef
from .text_can_spec import CANTextSpec


@dataclass(frozen=True)
class DecodedCANRecord:
    """保留一条原帧及本次所需原信号值；非decoded记录的values必须为空。"""

    source: str  # 当前来源名称。
    input_index: int  # 原输入列表位置。
    sequence: int  # 全部文件连续的原帧序号，不仅是参与计算的序号。
    raw: RawCANRecord | _UntimedBLFRecord  # 保留原帧；无时间需求的BLF记录明确不提供时间。
    values: tuple[tuple[str, int | float | bool | None], ...]  # 规范CAN字段键到DBC物理值。
    status: str  # decoded/unknown/unselected/non_data；不把错误记成unknown。
    frame_values: tuple[tuple[str,int | float | bool | None],...] = ()  # 显式重建所需原物理字段。
    frame_layout: tuple[tuple[str,int],...] = ()  # 当次复用选择器的原始码值。

    def __post_init__(self):
        """核记录冻结结构。参数: 无。返回: None。异常: 来源、位置、状态或值结构非法。
        """
        self._validate(None)

    @classmethod
    def _from_bound_values(cls, source, input_index, sequence, raw, values, status,
                           frame_values, frame_layout, known_fields):
        """用本次绑定已经解析的字段名建立内部记录，其余检查与公开构造相同。

        参数: 前八项与记录字段相同；known_fields为当前读取器从已验证绑定取得的字段键集合。
        返回: 新的冻结DecodedCANRecord，不持有额外的绑定副本。
        异常: 字段不在当前绑定中、值类型或记录结构不合法时拒绝。
        外部构造仍调用完整字段解析；此入口只供同次解码结果复用绑定检查。
        """
        record = object.__new__(cls)
        # 仅安装当前固定模型的八项字段，不按输入提供的属性名恢复对象。
        for name, value in zip(('source', 'input_index', 'sequence', 'raw', 'values',
                                'status', 'frame_values', 'frame_layout'),
                               (source, input_index, sequence, raw, values, status,
                                frame_values, frame_layout)):
            object.__setattr__(record, name, value)
        record._validate(known_fields)
        return record

    def _validate(self, known_fields):
        """检查固定记录，内部已绑定键只核成员关系。

        参数: known_fields为本次已解析字段集合，None表示公开入口需要完整解析。
        返回: None。异常: 非法结构、未知字段、重复键或无值状态携带数据。
        """
        # 该模型不开放任意对象值，也不在外部构造时接受重复字段覆盖。
        require_identifier(self.source,'decoded_can.source')
        if (type(self.raw) not in (RawCANRecord,_UntimedBLFRecord) or type(self.input_index) is not int or self.input_index < 0
                or type(self.sequence) is not int or self.sequence < 0 or type(self.values) is not tuple
                or self.status not in ('decoded','unknown','unselected','non_data')):
            raise ValueError('Invalid decoded CAN record structure or state')
        keys = set()
        for pair in self.values:
            if type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str or type(pair[1]) not in (int,float,bool,type(None)):
                raise TypeError('Decoded values need standard field keys and number or None values')
            if known_fields is None:
                can_field_from_key(pair[0])
            elif pair[0] not in known_fields:
                raise ValueError('A decoded CAN field is not in the current bindings')
            if pair[0] in keys:
                raise ValueError('Duplicate decoded CAN field')
            keys.add(pair[0])
        if self.status != 'decoded' and self.values:
            raise ValueError('A frame that was not decoded cannot carry signal values')
        for pairs,kinds in ((self.frame_values,(int,float,bool,type(None))),(self.frame_layout,(int,))):
            if type(pairs) is not tuple or len(pairs)>4096 or any(type(p) is not tuple or len(p)!=2 or type(p[0]) is not str
                    or not p[0] or type(p[1]) not in kinds for p in pairs) or len({p[0] for p in pairs})!=len(pairs):
                raise ValueError('Invalid rebuilt values or layout')
        if self.status!='decoded' and (self.frame_values or self.frame_layout):
            raise ValueError('A frame that was not decoded cannot have rebuilt values')


# 整块解码（PERF-ROUND3-01/G6；原始报文CSV的整段解码为G4）。开关设为0时保持逐帧解码，用于对照与排查。
BLOCK_DECODE = os.environ.get('CHRONAXIS_BLOCK_DECODE', '1') != '0'


class CANTextDecodeRead:
    """拥有单次DBC和逐文件解析器；EOF后保有限元数据到显式close。"""

    def __init__(self, spec, budget, signals, *, check_cancel=None, database_context=None, classify_unselected=True, cycle_fields=(), metadata_fields=(), integrity=True, trace=True, retain_source_time=True, selected_ids=None, time_frame_ids=None, emit_frame_ids=None, blf_time_scope='source',legacy_blf_decode=False,serial_blf_policy=None,post_decode_frame_ids=None):
        """只核声明并预约固定费用。参数: spec来源、budget账本、signals所需定义tuple、check_cancel取消回调；classify_unselected保旧逐帧分类，消息消费者无需区分无关ID是否在DBC中；cycle_fields只请求初始化周期，metadata_fields只请求候选，两者不加入解码投影。

        time_frame_ids仅在无需完整顺序/原帧导出时传入：选中通道/ID之间必须有序，
        其他帧仍用于同次来源最早/最晚时间统计，不交付给计算或作为单调性前点。
        selected_ids仅供不需要全来源观测或原帧导出的纯消息计算使用：原始CSV先按ID跳过
        无关行；None保留全部行。count保原始行计数，retained_count只数实际交付的记录。
        legacy_blf_decode默认False；纯can_blf转接保留legacy长度政策和DecodeError缺值行为。
        serial_blf_policy仅纯BLF串行设置requested/all：唯一ID沿原数据库入口的普通异常
        缺值处理，多定义ID按实际帧型直接解码；all还核完整值。并行和文本政策保持独立。
        post_decode_frame_ids仅串行all且无原帧导出时传入有限ID集合：每帧完成解码和
        完整值检查后再跳过无消费者的帧。None交付全部帧；计数只数实际交付。
        纯BLF串行沿用按ID检查时间和交付，通道由后续绑定筛选；其他来源按通道及ID。

        返回: 未开始读取的owner。异常: 声明/预算错误；持续清理失败附text_can_cleanup_owner。
        """
        # 构造不访问DBC/输入；只接受显式同来源、同通道且唯一的别名定义。
        if (type(spec) is not CANTextSpec or not isinstance(budget,ResourceBudget)
                or type(signals) is not tuple or len(signals) > 4096
                or any(type(item) is not SignalDefinition or item.source != spec.name for item in signals)
                or check_cancel is not None and not callable(check_cancel)):
            raise TypeError('Text CAN reading needs the static settings, a budget and the needed signal definitions')
        if type(classify_unselected) is not bool:
            raise TypeError('classify_unselected must be bool')
        if type(legacy_blf_decode) is not bool or (legacy_blf_decode and
                (spec.decode_policy!='legacy' or any(type(item) is not BLFSpec for item in spec.inputs))):
            raise ValueError('legacy_blf_decode is only for the BLF-only legacy path')
        self._legacy_blf_decode=legacy_blf_decode
        if serial_blf_policy not in (None,'requested','all') or (serial_blf_policy is not None and any(type(item) is not BLFSpec for item in spec.inputs)):
            raise ValueError('The BLF-only serial policy needs requested/all and BLF input only')
        self._serial_blf_policy=serial_blf_policy
        if post_decode_frame_ids is not None and serial_blf_policy!='all':
            raise ValueError('Projection after decoding is only for the BLF-only serial all policy')
        self._post_decode_frame_ids=None if post_decode_frame_ids is None else frozenset(post_decode_frame_ids)
        self._duplicate_ids=frozenset()
        if len({item.name for item in signals}) != len(signals):
            raise ValueError('Text CAN names must be unique')
        from ..legacy.dbc_cycles import require_cycle_fields
        require_cycle_fields(cycle_fields,spec.channel)
        require_cycle_fields(metadata_fields,spec.channel)
        self._metadata_fields = metadata_fields
        self._selected_ids = selected_ids
        # 并行传输只发送实际消费者需要的帧；时间检查和来源范围仍在筛选前完成。
        self._emit_frame_ids = None if emit_frame_ids is None else frozenset(emit_frame_ids)
        self._blf_time_scope=blf_time_scope
        self.first_order_time = None
        if time_frame_ids is not None and (type(time_frame_ids) is not tuple or len(time_frame_ids)>4096
                or any(type(value) is not int or not 0 <= value <= 0x1fffffff for value in time_frame_ids)):
            raise ValueError('CAN IDs in the time check must be a finite tuple of valid integers')
        if time_frame_ids is not None and spec.input_check == 'full':
            raise ValueError('A full input check cannot limit the time order check')
        self._time_frame_ids = None if time_frame_ids is None else frozenset(time_frame_ids)
        self._last_selected_time = None
        # 只交出指定ID的CSV读取器：当前已核对交界的文件，以及上一文件最后一行的时间（按全部行）。
        self._csv_file = self._csv_last = None
        # 首个取得日期参照的文件及其日期；分卷交界回退时据此给出按日期的处理建议。
        self.anchor_ns = None
        self.anchor_has_fraction = False
        parsed = tuple((item,can_field_from_key(item.field)) for item in signals)
        if any(field.channel != spec.channel for _,field in parsed):
            raise ValueError('The text CAN field channel does not match the source')
        # 所有资源槽先安装，任何后续预算/读取错误均可由同一个owner关闭。
        self.spec,self._budget,self.signals,self._fields = spec,budget,signals,parsed
        self._cycle_fields = cycle_fields
        if type(integrity) is not bool: raise TypeError("integrity must be bool")
        self._integrity=integrity
        self._trace=trace
        self._retain_source_time=retain_source_time
        self._check_cancel = check_cancel
        self._classify_unselected = classify_unselected
        self._binding_resolver = None
        self._database_context=database_context
        self._extra_fields=() if database_context is None else database_context.extra_fields
        self._frame_values=self._frame_layout=()
        self._known_field_keys = None
        # 位段信号（BIT-SIGNAL-01）：帧比位段所需字节短的帧数，按字段键累计；运行结束时写进说明。
        self.short_bit_frames = {}
        self._held_cost = self._fixed_cost = self._dbc_cost = self._metadata_cost = 0
        self._db = self._raw = self._metadata = None
        # 是否已完成首次准备（加载DBC、建绑定）；没有DBC的来源准备后_db仍为None，不能再用_db判断（FRAME-CONVERT-01）。
        self._prepared = False
        self._input_index = 0
        self._completed_count = 0
        self.count = self.decode_calls = self.retained_count = 0
        self.full_check_count = 0
        self.first_ns = self.last_ns = None
        # 已读完的各文件的(帧数, 最早, 最晚分析时间)，先后与输入相同；写报告时用（HTML-REPORT-01/C3）。
        self.file_facts = []
        self._closed = self._exhausted = self._failed = self._closing = False
        try:
            # 固定费用包含所需字段、路径和DBC元数据；不保存随原帧数增长的列表。
            cost = 131072 + _metadata_bytes((signals,self._extra_fields,selected_ids,time_frame_ids))*16
            if cycle_fields or metadata_fields:
                cost += 16384 + _metadata_bytes((cycle_fields,metadata_fields))*32
            if database_context is not None:
                database_context.require_open()
                if database_context.path!=spec.dbc_path or database_context._budget is not budget:
                    raise ValueError('A shared DBC context must match the current file and shared budget')
            cost += sum(1024+len(str(item.path).encode('utf-8'))*16 for item in spec.inputs)
            _reserve_owned_ram(self,cost,'_fixed_cost')
        except BaseException as error:
            _cleanup_owner(self,error,'text_can_cleanup_owner','text CAN setup')
            raise

    @property
    def closed(self):
        """返回真实资源关闭事实。参数: 无。返回: bool。异常: 无。
        """
        return self._closed

    @property
    def exhausted(self):
        """区别真实全文件EOF与提前close。参数: 无。返回: bool。异常: 无。
        """
        return self._exhausted

    @property
    def metadata(self):
        """取得本次实际DBC事实。参数: 无。返回: 冻结Mapping。异常: 未启动或已关闭时ResultClosedError。
        """
        if self._metadata is None:
            raise ResultClosedError('Text CAN has no DBC metadata from this run yet')
        return self._metadata

    def prepare_metadata(self):
        """只初始化一次DBC，供计算在首帧前取得周期。

        参数: 无。返回: 同次冻结元数据。异常: 失败/关闭拒绝，启动错误交实际owner清理。
        不打开原始文件，不改变EOF状态。
        """
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('Text CAN reading is closed or failed')
        try:
            if self._metadata is None:
                self._start()
            return self.metadata
        except BaseException as error:
            self._failed = True
            _cleanup_owner(self, error, 'text_can_cleanup_owner', 'text CAN start')
            raise

    def _start(self):
        """一次加载并核所需定位/单位。参数: 无。返回: None。异常: 原DBC/I/O/预算或单位不符。
        """
        # 只有首次next进入此处；为库的DBC对象图和哈希缓冲预约保守费用，不声称RSS硬上限。
        from ..can_dependencies import import_can_dependency
        cantools = import_can_dependency('cantools')
        if self.spec.dbc_path is None:
            self._start_without_dbc(cantools)
            return
        if self._database_context is None:
            size = self.spec.dbc_path.stat().st_size
            _reserve_owned_ram(self,1048576+size*64,'_dbc_cost')
            before_stat=self.spec.dbc_path.stat()
            before=None
            if self._integrity:
                with self.spec.dbc_path.open('rb') as stream:
                    before = file_digest(stream,'sha256').hexdigest()
            self._db = load_dbc_file(str(self.spec.dbc_path), cantools)
        else:
            # 新文本读取和新输出共用同一已付费DBC；借用结束不能替父owner释放费用。
            self._database_context.require_open()
            self._db=self._database_context.database
            before=self._database_context.sha256
        fields = tuple(dict.fromkeys((*[field for _,field in self._fields],*self._extra_fields)))
        # 仅缓存已冻结声明的规范键；范围固定，避免每条消息重建相同JSON字段键。
        self._field_keys={field:field.key for field in fields}
        # 与字段字典共用已预付的声明空间；只保存引用，不复制每帧字段或扩大声明范围。
        self._known_field_keys = frozenset(self._field_keys.values())
        from ..legacy.binding import FrameBindingResolver
        self._binding_resolver = FrameBindingResolver(self._db, fields)
        if self._serial_blf_policy is not None:
            from collections import Counter
            self._duplicate_ids=frozenset(key for key,count in Counter(message.frame_id for message in self._db.messages).items() if count>1)
        if self._cycle_fields or self._metadata_fields:
            fields=tuple(dict.fromkeys((*fields,*self._cycle_fields,*self._metadata_fields)))
            facts=_field_metadata(self._db,fields,cycle_fields=self._cycle_fields)
        else:
            facts = _field_metadata(self._db,fields)
        # 已知非空DBC单位与input_unit逐字核对；缺单位不伪装成已认证单位。
        for definition,field in self._fields:
            unit = next(item['unit'] for item in facts if item['locator']==field_to_dict(field))
            if unit not in (None,'') and unit != definition.input_unit:
                raise ValueError('The DBC unit differs from input_unit: '+definition.name)
        if self._database_context is None:
            after=None
            if self._integrity:
                with self.spec.dbc_path.open('rb') as stream:
                    after = file_digest(stream,'sha256').hexdigest()
            after_stat=self.spec.dbc_path.stat()
            changed=(before_stat.st_size,before_stat.st_mtime_ns,before_stat.st_ino)!=(after_stat.st_size,after_stat.st_mtime_ns,after_stat.st_ino)
            if changed or before != after:
                raise ValueError('The DBC changed while it was being loaded')
        # EOF后仍保留单位/定位等事实；与DBC对象图分开付费，不能随DBC释放而漏账。
        _reserve_owned_ram(self,4096+_metadata_bytes(freeze_metadata(facts))*16
            +len(str(self.spec.dbc_path).encode('utf-8'))*16,'_metadata_cost')
        self._metadata = freeze_metadata({'profile':'can-text-v1','dbc_path':str(self.spec.dbc_path),
            'dbc_sha256':before,'fields':facts,'decode_choices':False,'allow_truncated':True,
            'selected_length_check':'legacy' if self._legacy_blf_decode else 'partial' if self.spec.decode_policy=='partial' else 'exact',
            'decode_scope':self._serial_blf_policy or 'requested','cantools_version':cantools.__version__,
            'record_check_scope':'selected_ids' if ((self.spec.source_type=='raw_can_csv' and (self._selected_ids is not None or self._emit_frame_ids is not None and self.spec.input_check=='auto')) or (self._serial_blf_policy is not None and self._emit_frame_ids is not None and self.spec.input_check=='auto')) else 'source',
            'time_order_check_scope':'none' if self._blf_time_scope=='none' else 'selected_ids' if self._time_frame_ids is not None else 'source'})
        self._prepared = True

    def _start_without_dbc(self, cantools: 'ModuleType') -> None:
        """来源没有DBC时的首次准备：不加载DBC。没有信号时只交付原帧与时间（FRAME-CONVERT-01）；
        信号全是位段写法时（BIT-SIGNAL-01）照常建绑定，直接按字节和位取值。

        参数: cantools (module): 已导入的cantools，只用来记录版本。
        返回: None。
        异常: ValueError为没有DBC却要解码DBC信号、要DBC周期或借用DBC上下文（规划阶段已拒绝，这里防止直接调用时出错）；预算错误。
        """
        fields = tuple(dict.fromkeys(field for _,field in self._fields))
        # 要周期或只作时钟的字段不解码取值，但同样必须是位段字段：周期取信号声明的period，不查DBC。
        described = tuple(dict.fromkeys((*fields,*self._cycle_fields,*self._metadata_fields)))
        if (any(not is_bit_field(field.signal) for field in described) or self._extra_fields or self._database_context is not None):
            raise ValueError('The source has no DBC, so signals cannot be decoded; write dbc_by_channel for the source')
        # 没有信号时绑定表为空，每帧都没有要解码的字段；原始CSV缺帧型列时也不能从DBC补。
        from ..legacy.binding import FrameBindingResolver
        self._binding_resolver = FrameBindingResolver(None, fields)
        self._field_keys = {field:field.key for field in fields}
        self._known_field_keys = frozenset(self._field_keys.values())
        facts = _field_metadata(None,described,cycle_fields=self._cycle_fields)
        _reserve_owned_ram(self,4096+_metadata_bytes(freeze_metadata(facts))*16,'_metadata_cost')
        self._metadata = freeze_metadata({'profile':'can-text-v1','dbc_path':None,
            'dbc_sha256':None,'fields':facts,'decode_choices':False,'allow_truncated':True,
            'selected_length_check':'legacy' if self._legacy_blf_decode else 'partial' if self.spec.decode_policy=='partial' else 'exact',
            'decode_scope':self._serial_blf_policy or 'requested','cantools_version':cantools.__version__,
            'record_check_scope':'selected_ids' if ((self.spec.source_type=='raw_can_csv' and (self._selected_ids is not None or self._emit_frame_ids is not None and self.spec.input_check=='auto')) or (self._serial_blf_policy is not None and self._emit_frame_ids is not None and self.spec.input_check=='auto')) else 'source',
            'time_order_check_scope':'none' if self._blf_time_scope=='none' else 'selected_ids' if self._time_frame_ids is not None else 'source'})
        self._prepared = True

    def _decode(self, raw):
        """给本条原帧分类并按需解码。参数: raw为本次实际RawCANRecord。返回: (values,status)。

        异常: 所选政策的长度检查或非DBC解码错误。文本legacy遇DecodeError停止；
        strict/partial及明确的纯BLF legacy转接将其记为本条无值，缺失信号不沿用前值。
        """
        frame = raw.frame
        self._frame_values=self._frame_layout=()
        # 位段字段表（BIT-SIGNAL-01）；配置里没有位段信号时为空，下面的DBC路径与原来逐行相同。
        bits = self._binding_resolver.bits
        # 没有DBC也没有位段信号：不解码，原帧照常交付（FRAME-CONVERT-01）。
        if self._db is None and not bits:
            return (), 'unselected'
        # 普通文本政策不从远程/错误帧生成信号；纯BLF legacy沿旧政策尝试解码。
        if (frame.is_remote_frame or frame.is_error_frame) and not self._legacy_blf_decode:
            return (),'non_data'
        selected = self._binding_resolver.fields_for(frame)
        decode_all = self._serial_blf_policy == 'all'
        if not selected and not decode_all:
            if not self._classify_unselected:
                return (),'unselected'
            return (), 'unselected' if self._db is not None and any(message.frame_id == frame.arbitration_id for message in self._db.messages) else 'unknown'
        message = self._binding_resolver.message_for(frame, selected) if selected else None
        if message is not None:
            try:
                check_decode_length(frame,message.length,
                    'strict' if self.spec.decode_policy == 'legacy' and not self._legacy_blf_decode else self.spec.decode_policy)
            except ValueError as error:
                raise CANTextError(raw.path,raw.line_number,str(error)) from error
        from cantools.database.errors import DecodeError
        self.decode_calls += 1
        if self._serial_blf_policy is not None:
            try:
                values=decode_serial_frame(self._db,frame,message,self._duplicate_ids)
            except (ValueError,KeyError) as error:
                raise CANTextError(raw.path,raw.line_number,'Failed to decode a frame defined in the DBC: '+str(error)) from error
        else:
            try:
                # 这一帧只选中位段字段时没有DBC定义可解（BIT-SIGNAL-01），值由下面的位段解码给出；其余情况与原来相同。
                values = {} if message is None else message.decode(frame.data, decode_choices=False, allow_truncated=True)
            except DecodeError as error:
                if self.spec.decode_policy == 'legacy' and not self._legacy_blf_decode:
                    raise CANTextError(raw.path,raw.line_number,'Failed to decode a frame defined in the DBC: '+str(error)) from error
                values = {}
            except (ValueError,KeyError) as error:
                raise CANTextError(raw.path,raw.line_number,'Failed to decode a frame defined in the DBC: '+str(error)) from error
        if decode_all:
            # 显式完整诊断保留旧全部值与64KiB限制；正常requested不构造这份副本。
            from ..legacy.records import LegacyDecodedFrame
            LegacyDecodedFrame(self._completed_count+raw.sequence,frame,values)
        if message is not None and self._database_context is not None and any(rule.matches(frame) for rule in self._database_context.rules):
            from ..legacy.binding import field_matches
            names={field.signal for field in self._extra_fields if field_matches(field, frame)}
            self._frame_values=tuple((name,value) for name,value in values.items() if name in names)
            self._frame_layout=tuple((signal.name,int(signal.conversion.numeric_scaled_to_raw(values[signal.name])))
                for signal in message.signals if signal.is_multiplexer and signal.name in values)
        if bits:
            # 位段字段（BIT-SIGNAL-01）各用自己的定义取值；only_if不符或帧太短的不在taken里，这一帧就不交付它，
            # 不当作一次无效更新。位段不做DBC那样的整帧长度检查：没有声明的报文长度可比，按每个位段所需的字节判断。
            try:
                taken = dict(self._binding_resolver.bit_values(frame, selected, self.short_bit_frames))
            except (DecodeError,ValueError,KeyError) as error:
                raise CANTextError(raw.path,raw.line_number,'Failed to take bits from a frame: '+str(error)) from error
            result = tuple((self._field_keys[field],taken[field] if field in bits else values.get(field.signal))
                           for field in dict.fromkeys(selected) if field not in bits or field in taken)
            # 只有位段字段而一个都不带时，与不含所需信号的帧同样处理。
            return (result,'decoded') if result else ((),'unselected')
        # 同一原字段可有多个分析别名；只交付一次物理值，额外转换由pack_decoded按别名执行。
        return tuple((self._field_keys[field],values.get(field.signal)) for field in dict.fromkeys(selected)),'decoded'

    def __iter__(self):
        """迭代同次读取。参数: 无。返回: self。异常: 无。
        """
        return self

    def _time_selected(self, frame):
        """判断此帧是否属于所需通道与ID；不解码、不改时间。

        参数: frame为已解析原帧。返回: bool；None选择全部帧。异常: 无。
        纯BLF串行按ID沿用旧时间范围，其他来源同时匹配通道；同ID帧型交绑定解析器核对。
        """
        return self._time_frame_ids is None or ((self._serial_blf_policy is not None
            or frame.channel == self.spec.channel) and frame.arbitration_id in self._time_frame_ids)

    def _open_input(self) -> None:
        """打开当前这个输入文件，按它的格式选读取器。参数: 无。返回: None。异常: 打开、格式或预算错误；没有返回的读取器由本对象接管清理。"""
        # 实际parser owner在创建成功后安装；失败的未返回owner也必须接管清理。
        item = self.spec.inputs[self._input_index]
        factory = {'asc': ASCRead, 'blf': BLFRead, 'mdf': MDFRead, 'csv': CANCSVRead}[frame_kind(item)]
        try:
            self._raw = factory(item,self._budget,check_cancel=self._check_cancel,
                retain_original=self._trace,retain_source_time=self._retain_source_time or self._trace,
                **({'flag_resolver':self._binding_resolver.missing_flags,
                    'selected_ids':self._selected_ids,
                    # PERF-ROUND3-01/G4：input_check为auto时，用不到的行只读ID，不再逐行核对；full仍核对全部行。
                    **({'emit_frame_ids':tuple(sorted(self._emit_frame_ids)),'channel':self.spec.channel,
                        'skip_unused_rows':self.spec.input_check=='auto'}
                       if self._emit_frame_ids is not None and self._selected_ids is None else {})} if factory is CANCSVRead else
                   {'time_selector':self._time_selected if self._time_frame_ids is not None else None,
                    'previous_exact_time':self._last_selected_time,
                    'first_anchor_ns':self.anchor_ns,
                    # PERF-ROUND3-01：只核所需帧的顺序时，其余普通数据行不必逐行解析；读取器按全部帧统计帧数与首末时间。
                    **({'project_ids':frozenset(self._time_frame_ids),'project_channel':self.spec.channel}
                       if self._time_frame_ids is not None else {})} if factory is ASCRead else
                   {} if factory is MDFRead and self._emit_frame_ids is None else {'emit_frame_ids':self._emit_frame_ids,'channel':self.spec.channel} if factory is MDFRead else
                   {'emit_frame_ids':self._emit_frame_ids,'channel':None if self._serial_blf_policy is not None else self.spec.channel,
                    'binary_time':self._serial_blf_policy is not None,
                    'previous_order_ns':int(self._last_selected_time.scaleb(9)) if self._serial_blf_policy is not None and self._last_selected_time is not None else None,
                    'projection_only':self.spec.input_check=='auto',
                    'time_scope':self._blf_time_scope,
                    'time_check_all':self._time_frame_ids is None} if self._emit_frame_ids is not None else {'binary_time':True} if factory is BLFRead and self._serial_blf_policy is not None else {}))
        except BaseException as error:
            self._raw = (getattr(error,'asc_read_cleanup_owner',None)
                or getattr(error,'raw_csv_cleanup_owner',None) or getattr(error,'blf_read_cleanup_owner',None)
                or getattr(error,'mdf_read_cleanup_owner',None))
            raise

    def _finish_input(self) -> None:
        """当前输入文件读完：计入帧数、首末时间与先后的比较点，关闭它，换下一个。参数: 无。返回: None。异常: 关闭错误。"""
        # 单文件真实EOF才换下一文件；不重排输入、不从头回退另一个parser。
        self.count = self._completed_count + self._raw.count
        self._completed_count = self.count
        # full及all是主动全检；这里只累计auto实际发生的非原生回退。
        if isinstance(self._raw, BLFRead) and self.spec.input_check == 'auto' and self._serial_blf_policy != 'all':
            self.full_check_count += self._raw.full_check_count
        self._blf_observation()
        self._asc_observation()
        self._mdf_observation()
        self._csv_observation(True)
        if isinstance(self._raw, ASCRead):
            # full模式的最后元数据时刻也延续；按需模式只保所需帧，空文件不清零。
            self._last_selected_time = self._raw.last_exact_time
            first=self._raw.first_exact_time
            if first is not None and (self.first_order_time is None or first<self.first_order_time):
                self.first_order_time=first
        self.file_facts.append(self._file_fact())
        self._raw.close()
        self._raw = None
        self._input_index += 1

    def _file_fact(self) -> tuple:
        """取刚读完的文件的帧数与首末时间，只用读取时已经有的值，不多读也不多算。

        参数: 无。返回: (帧数, 最早, 最晚分析时间的纳秒)；不知道整个文件的首末时间时后两项为None。异常: 无。
        不知道的情形: BLF只看目标报文的时间或完全不看时间；原始报文CSV只解析目标行；一个来源有多个文件、读取器又逐条交出全部帧，
            这时只累计了整个来源的首末，分不到各文件。
        """
        raw = self._raw
        if isinstance(raw, BLFRead) and self._blf_time_scope != 'source' or isinstance(raw, CANCSVRead) and self._selected_ids is not None:
            return raw.count, None, None
        first, last = getattr(raw, 'first_ns', None), getattr(raw, 'last_ns', None)
        if first is None and len(self.spec.inputs) == 1:
            first, last = self.first_ns, self.last_ns
        return raw.count, first, last

    def __next__(self):
        """逐条交付原帧和所需解码值。参数: 无。返回: DecodedCANRecord。异常: EOF/定位数据错/原I/O、预算、取消。
        """
        if self._closed or self._exhausted:
            raise StopIteration
        if self._closing or self._failed:
            raise ResultClosedError('Text CAN reading has failed or is closing')
        try:
            if self._check_cancel is not None:
                self._check_cancel()
            if self._database_context is not None:
                self._database_context.require_open()
            if not self._prepared:
                self._start()
            while self._input_index < len(self.spec.inputs):
                if self._raw is None:
                    self._open_input()
                try:
                    raw = next(self._raw)
                except StopIteration:
                    self._finish_input()
                    continue
                # 来源范围与时序输入不是一回事：范围取同次读到的极值，不要求无关帧有序。
                if raw.time_ns is not None:
                    self.first_ns = raw.time_ns if self.first_ns is None else min(self.first_ns,raw.time_ns)
                    self.last_ns = raw.time_ns if self.last_ns is None else max(self.last_ns,raw.time_ns)
                self.count = self._completed_count + self._raw.count
                self._blf_observation()
                self._asc_observation()
                self._mdf_observation()
                self._csv_observation(False)
                # 首个取得日期参照的文件即为分卷建议的基准；并行时每个工作读取器只处理一个文件。
                if self.anchor_ns is None and getattr(self._raw,'anchor_ns',None) is not None:
                    self.anchor_ns,self.anchor_has_fraction = self._raw.anchor_ns,self._raw.anchor_has_fraction
                if not self._time_selected(raw.frame):
                    continue
                # ASC只借当前比较点，避免跨文件舍入为同一ns后漏掉精确回退。
                # 其他格式沿用其原有整数ns精度；不在每条记录中保存双份时间。
                current_time = (self._raw.last_exact_time if isinstance(self._raw, ASCRead)
                                else None if raw.time_ns is None else Decimal(f'{raw.time_ns}e-9'))
                if current_time is not None and self._last_selected_time is not None and current_time < self._last_selected_time:
                    # 已有逐文件偏移（手写或运行开始自动补的，FIX-RIGID-01/B2）时不再建议按日期写offset，只说明整秒日期或顺序问题。
                    raise CANTextError(raw.path,raw.line_number,boundary_message(self._last_selected_time,current_time,
                        relative=isinstance(self._raw,ASCRead) and self._raw.spec.time_reference=='relative' and not self._raw.spec.file_offset_ns,name=raw.path.name,
                        current_anchor=getattr(self._raw,'anchor_ns',None),first_anchor=self.anchor_ns,
                        current_fraction=getattr(self._raw,'anchor_has_fraction',False)))
                self._last_selected_time = current_time
                if self.first_order_time is None:
                    self.first_order_time = current_time
                if self._emit_frame_ids is not None and ((self._serial_blf_policy is None
                        and raw.frame.channel != self.spec.channel) or raw.frame.arbitration_id not in self._emit_frame_ids):
                    continue
                values,status = self._decode(raw)
                if self._post_decode_frame_ids is not None and raw.frame.arbitration_id not in self._post_decode_frame_ids:
                    continue
                result = DecodedCANRecord._from_bound_values(
                    self.spec.name, self._input_index, self._completed_count + raw.sequence,
                    raw, values, status, self._frame_values, self._frame_layout,
                    self._known_field_keys)
                # 来源范围已在筛选前统计；原序号和count包含跳过行，retained_count仅数交付。
                self.retained_count += 1
                return result
            # EOF后释放大DBC图，有限事实保留到显式close，供父层先接收并付费。
            self._db = self._binding_resolver = None
            _release_owned_ram(self,self._dbc_cost,'_dbc_cost')
            self._exhausted = True
            raise StopIteration
        except StopIteration:
            raise
        except BaseException as error:
            self._failed = True
            _cleanup_owner(self,error,'text_can_cleanup_owner','text CAN reading')
            raise

    def block_columns(self, raw_sequence: bool):
        """把下一块BLF里挑中的帧（或原始报文CSV里下一段要交出的行，见_csv_columns）整批解码成一个列块
        （PERF-ROUND3-01/G6、G4），不为每一帧建记录。

        参数:
            raw_sequence (bool): True时序号列取各帧在原文件内的帧序号（工作进程用），False时取全部文件连续的序号
                （与逐条交付的记录相同）。
        返回: CANColumnChunk（至少一行）；现在不能整批处理时为None——调用方照常逐条next，由逐条路径处理这一块或报错。
        异常: 读取下一块时与逐帧读取相同的错误。
        只在最常见的读法上启用：纯BLF按ID挑帧、有DBC、没有位段信号、不保留原帧与记录时间、不带重采样用的DBC上下文；
        单个BLF文件的串行读法只在按需解码（requested）时启用，全部解码（all）仍逐帧。一块里只要有一处逐帧解码时可能报错或要特别处理的情况（数据长度与DBC不符、
        同一绑定对上多种帧型、时间早于上一文件的结尾等），这一块就整块留给逐条路径，报错与原来相同。
        各列与逐条解码后收成的列块相同：时间、序号、帧身份与字段键相同的行归一种布局，布局按首次出现的先后排列；
        规整的信号整批取值（dbc_columns），其余信号逐帧调用cantools。
        """
        raw = self._raw
        if BLOCK_DECODE and type(raw) is CANCSVRead:
            return self._csv_columns(raw, raw_sequence)
        if type(self.spec.inputs[min(self._input_index, len(self.spec.inputs) - 1)]) is MDFSpec:
            return self._mdf_columns(raw_sequence)
        if (not BLOCK_DECODE or type(raw) is not BLFRead or not self._prepared or self._db is None or self._binding_resolver.bits
                or self._serial_blf_policy not in (None, 'requested') or self._legacy_blf_decode or self._database_context is not None
                or self._post_decode_frame_ids is not None or self._emit_frame_ids is None or self._trace
                or self._retain_source_time or self._closed or self._failed
                or (self._time_frame_ids is not None and not self._emit_frame_ids <= self._time_frame_ids)):
            return None
        import numpy as np
        from ..execution.can_columns import CANColumnChunk, _typed
        try:
            while True:
                found = raw.selected_block()
                if found is None:
                    return None
                block, chosen = found
                if not chosen.size:
                    # 这一块没有目标帧：整批计入首末时间与帧数，接着看下一块。
                    raw.take_block(block, chosen)
                    self._after_block(raw)
                    continue
                built = self._block_layouts(block, chosen, np, _typed)
                if built is None:
                    raw.leave_block()
                    return None
                layouts, rows, columns, decoded = built
                # 时间不早于上一条交付的目标帧（跨文件时是上一文件的最后一条）；早了就留给逐条路径按原文字报错。
                if self._last_selected_time is not None:
                    first_seconds = float(block.seconds[int(chosen[0])])
                    if Decimal(f'{raw._mapped(first_seconds)}e-9') < self._last_selected_time:
                        raw.leave_block()
                        return None
                sequences, times = raw.take_block(block, chosen)
                self._after_block(raw)
                self._last_selected_time = Decimal(f'{int(times[-1])}e-9')
                if self.first_order_time is None:
                    self.first_order_time = Decimal(f'{int(times[0])}e-9')
                self.decode_calls += decoded
                self.retained_count += len(times)
                if not raw_sequence:
                    sequences = sequences + self._completed_count
                return CANColumnChunk(times, None, sequences, layouts, rows, columns)
        except StopIteration:
            raise
        except BaseException as error:
            self._failed = True
            _cleanup_owner(self,error,'text_can_cleanup_owner','text CAN reading')
            raise

    @property
    def block_boundary(self) -> bool:
        """当前BLF读取器是否正停在两块之间（上一块里挑中的帧已取完）。参数: 无。返回: bool。异常: 无。

        逐条收集列块的循环在这里停一下，下一次先试block_columns，使整块解码尽快接上。
        """
        raw = self._raw
        return (type(raw) is BLFRead and raw.block_done or type(raw) is CANCSVRead and self._csv_blocks(raw) and raw.run_done
                or type(raw) is MDFRead and self._mdf_blocks() and raw.run_done)

    def _mdf_blocks(self) -> bool:
        """MF4能否整段解码（只看读取设置）；条件与BLF的整块解码相同。参数: 无。返回: bool。异常: 无。"""
        ids, checked = self._emit_frame_ids, self._time_frame_ids
        return not (not BLOCK_DECODE or not self._prepared or self._db is None or self._binding_resolver.bits
                    or self._database_context is not None or self._trace or self._retain_source_time or self._closed or self._failed
                    or checked is not None and (ids is None or not ids <= checked))

    def _csv_blocks(self, raw: 'CANCSVRead') -> bool:
        """这个来源的原始报文CSV能否整段解码（只看读取设置，不看下一段的内容）。参数: raw为当前的原始报文CSV读取器。返回: bool。异常: 无。

        条件与BLF的整块解码相同（有DBC、没有位段信号、不保留原帧与记录时间等）；另要求读取器交出的行都参与时间先后的核对、
        都要交付——只核部分ID的先后、或交付前还要再筛ID时保持逐条读取。
        """
        return not (not BLOCK_DECODE or not self._prepared or self._db is None or self._binding_resolver.bits
                    or self._serial_blf_policy is not None or self._database_context is not None
                    or self._post_decode_frame_ids is not None or self._trace or self._retain_source_time or self._closed or self._failed
                    or self._time_frame_ids is not None or self._emit_frame_ids is not None and raw._emit is None)

    def _after_block(self, raw: 'BLFRead') -> None:
        """整批计入一块之后，更新帧数、来源时间范围和日期参照，与逐条读取时每条记录后的更新相同。

        参数: raw为当前BLF读取器。返回: None。异常: 无。
        """
        self.count = self._completed_count + raw.count
        self._blf_observation()
        if self.anchor_ns is None and raw.anchor_ns is not None:
            self.anchor_ns,self.anchor_has_fraction = raw.anchor_ns,raw.anchor_has_fraction

    def _block_layouts(self, block: object, chosen: object, np: object, typed: object):
        """把一块BLF里挑中的帧按帧身份分组并取出各字段的值。

        参数:
            block: 当前块。
            chosen: 挑中帧在块内的下标，升序。
            np: numpy模块。
            typed: 把一列Python值收成数组的函数（列块用的同一个）。
        返回: (布局tuple, 各布局的行号tuple, 各布局的值列tuple, 实际解码的帧数)；这一块不能整批处理时为None。
        异常: 无（逐帧路径会报错的情形都返回None，由它报出）。
        """
        from ..legacy.worker import _frame
        from ..results.direct_frames import EXTENDED_BIT, KIND_ERROR, KIND_FD, KIND_REMOTE
        frame_of = lambda member: _frame(block.message(int(chosen[member])))
        if block.classic is None:
            # 块里有CAN FD帧、错误帧或头版本2的对象：字段列另取；挑中的帧里有错误帧或不规整的CAN FD帧时留给逐条路径。
            found = block.columns(chosen)
            if found is None:
                return None
            kind, columns = found
            if bool((kind == KIND_ERROR).any()) or bool((columns.dlc > 15).any()):
                return None
            return self._layouts(block.channel[chosen], block.arbitration_id[chosen], columns.identifier >= EXTENDED_BIT, kind == KIND_REMOTE,
                                 columns.sizes(kind), lambda members: columns.data[members], frame_of, np, typed, kind == KIND_FD)
        flags, dlc, raw_id = block.classic
        flags, dlc, raw_id = flags[chosen], dlc[chosen].astype(np.int64), raw_id[chosen]
        if int(dlc.max()) > 15:
            # 经典帧的DLC大于15时“DLC应有的字节数”与实际的8个字节不符，逐帧路径在长度检查处报错。
            return None
        return self._layouts(block.channel[chosen], block.arbitration_id[chosen], (raw_id & 0x80000000) != 0, (flags & 0x80) != 0,
                             np.minimum(dlc, 8), lambda members: block.payloads(chosen[members]), frame_of, np, typed)

    def _layouts(self, *batch: object):
        """把一批帧分组取值；做不成时让绑定解析器回到分组之前的样子。

        参数: batch为_layout_groups的各参数。返回: 同_layout_groups。异常: 无。
        分组时每种帧都会在绑定解析器里登记见过的帧型。整批交付时登记的内容与先后无关；这批帧要改为逐条处理时必须退回，
        否则后面的帧型先登记了，逐条处理报出的就不是文件里最先出错的那一帧。
        """
        resolver, plans = self._binding_resolver, self.__dict__.setdefault('_block_plans', {})
        states = [(state, dict(state)) for state in (resolver.seen, resolver.resolved, plans)]
        built = self._layout_groups(*batch)
        if built is None:
            for state, before in states:
                state.clear()
                state.update(before)
        return built

    def _layout_groups(self, channel: object, identifier: object, extended: object, remote: object, sizes: object,
                 payloads_of: object, frame_of: object, np: object, typed: object, fast: object = None):
        """把一批数据帧与远程帧按帧身份分组并取出各字段的值（BLF的一块、MF4与原始报文CSV的一段共用）。

        参数:
            channel: 各帧的通道（从0起，int64数组）。
            identifier: 各帧的报文ID（不含扩展位）。
            extended: 各帧是否扩展帧（bool数组）。
            remote: 各帧是否远程帧（bool数组）。
            sizes: 各帧的数据字节数（0到8，CAN FD帧到64）。
            payloads_of: callable(组内各帧的位置数组) -> uint8矩阵，形状(帧数, 至少8)，字节数以外的列不看。
            frame_of: callable(一帧的位置) -> 这一帧的原帧（LegacyRawFrame），用来确定这种报文怎样解码。
            np: numpy模块。
            typed: 把一列Python值收成数组的函数（列块用的同一个）。
            fast: 各帧是否CAN FD帧（bool数组）；None表示都不是。
        返回: (布局tuple, 各布局的行号tuple, 各布局的值列tuple, 实际解码的帧数)；这批帧不能整批处理时为None。
        异常: 无（逐帧路径会报错的情形都返回None，由它报出）。
        """
        # 分组键：通道、是否CAN FD帧、是否远程帧、是否扩展帧、报文ID；稳定排序保持组内的先后。
        codes = (channel << 32) | (0 if fast is None else fast.astype(np.int64) << 31) | (remote.astype(np.int64) << 30) | (extended.astype(np.int64) << 29) | identifier
        order = np.argsort(codes, kind='stable')
        sorted_codes = codes[order]
        starts = np.flatnonzero(np.concatenate(([True], sorted_codes[1:] != sorted_codes[:-1])))
        stops = np.concatenate((starts[1:], [len(sorted_codes)]))
        policy = 'strict' if self.spec.decode_policy == 'legacy' else self.spec.decode_policy
        groups, decoded = [], 0
        for start, stop in zip(starts.tolist(), stops.tolist()):
            members = np.sort(order[start:stop])
            plan = self._group_plan(int(sorted_codes[start]), frame_of, int(members[0]))
            if plan is None:
                return None
            identity, keys, message, plans, names = plan
            if message is None:
                # 远程帧，或没有所选字段的帧：照常交付这一行，不带值。
                groups.append((int(members[0]), (identity, ()), members, ()))
                continue
            lengths = sizes[members]
            expected = message.length
            if policy != 'legacy' and bool((lengths != expected).any() if policy == 'strict' else (lengths > expected).any()):
                return None
            decoded += len(members)
            columns = None
            payloads = payloads_of(members)
            if plans is not None and int(lengths.min()) >= expected:
                columns = [plans.take(payloads, name) for name in names]
                if any(column is None for column in columns):
                    columns = None
            if columns is None:
                columns = self._group_values(payloads, lengths.tolist(), message, names, typed)
                if columns is None:
                    return None
            groups.append((int(members[0]), (identity, keys), members, tuple(columns)))
        # 布局按各自第一行出现的先后排列，与逐条收集时相同。
        groups.sort(key=lambda item: item[0])
        return (tuple(item[1] for item in groups), tuple(item[2].astype(np.intp) for item in groups),
                tuple(item[3] for item in groups), decoded)

    def _group_plan(self, code: int, frame_of: object, member: int):
        """取一种帧（通道、报文ID、帧型相同）的解码安排；每种帧只在第一次遇到时算一次。

        参数: code为分组键；frame_of为按位置建原帧的函数；member为这种帧的一个位置（用来建一条有代表性的原帧）。
        返回: (帧身份六元组, 字段键tuple, DBC报文或None, 整批取值对象或None, 信号名tuple)；
            逐帧路径在这种帧上会报错（绑定歧义等）时为None。
        异常: 无。
        """
        cache = self._block_plans
        if code in cache:
            return cache[code]
        from .dbc_columns import MessageColumns
        frame = frame_of(member)
        identity = (frame.channel, frame.arbitration_id, frame.is_extended_id, frame.is_fd, frame.is_remote_frame, frame.is_error_frame)
        plan = None
        try:
            if frame.is_remote_frame or frame.is_error_frame:
                plan = (identity, (), None, None, ())
            else:
                selected = self._binding_resolver.fields_for(frame)
                if not selected:
                    plan = (identity, (), None, None, ())
                else:
                    message = self._binding_resolver.message_for(frame, selected)
                    fields = tuple(dict.fromkeys(selected))
                    if message is not None:
                        columns = self.__dict__.setdefault('_message_columns', {})
                        if id(message) not in columns:
                            columns[id(message)] = MessageColumns(message)
                        plan = (identity, tuple(self._field_keys[field] for field in fields), message, columns[id(message)],
                                tuple(field.signal for field in fields))
        except ValueError:
            plan = None
        if plan is not None:
            cache[code] = plan
        return plan

    def _group_values(self, payloads: object, lengths: list, message: object, names: tuple, typed: object):
        """逐帧调用cantools取一组帧的值（不能整批取值的信号、数据比报文短的帧）。

        参数: payloads为这组帧的数据字节矩阵；lengths为各帧的数据字节数；message为DBC报文；
            names为要取的信号名；typed为把一列值收成数组的函数。
        返回: 各信号一列（数组或list）；逐帧路径在某一帧上会报错时为None。
        异常: 无。
        与_decode的处理相同：解码失败且政策不是legacy时这一帧各信号记为None；政策为legacy时逐帧路径会报错，这里返回None交给它。
        """
        from cantools.database.errors import DecodeError
        values = []
        if self._serial_blf_policy is not None:
            # 单个BLF文件的串行读法沿用它自己的解码政策：解码失败的帧各信号记为None，不报错（与_decode相同）。
            from types import SimpleNamespace
            for row, size in zip(payloads, lengths):
                values.append(decode_serial_frame(self._db, SimpleNamespace(arbitration_id=message.frame_id, data=row[:size].tobytes()),
                                                  message, self._duplicate_ids))
            return [typed([item.get(name) for item in values]) for name in names]
        for row, size in zip(payloads, lengths):
            try:
                values.append(message.decode(row[:size].tobytes(), decode_choices=False, allow_truncated=True))
            except DecodeError:
                if self.spec.decode_policy == 'legacy':
                    return None
                values.append({})
            except (ValueError, KeyError):
                return None
        return [typed([item.get(name) for item in values]) for name in names]

    def _mdf_columns(self, raw_sequence: bool):
        """把MF4里下一段要交出的帧整段解码成一个列块，不为每一帧建记录。

        参数: raw_sequence含义同block_columns。返回: CANColumnChunk（至少一行）；现在不能整段处理时为None，调用方照常逐条next。
        异常: 读取器的原错误。文件读完就地换下一个，所以每个文件的开头也能整段处理。一段里有错误帧、长度与DBC不符、
        早于上一条交出的帧这些情况时，这一段改为逐条交出，由逐条路径处理或报错。
        """
        if not self._mdf_blocks():
            return None
        import numpy as np
        from ..execution.can_columns import CANColumnChunk, _typed
        from .mdf_can import EXTENDED_BIT, KIND_FD, KIND_REMOTE
        try:
            while self._input_index < len(self.spec.inputs):
                if self._raw is None:
                    if type(self.spec.inputs[self._input_index]) is not MDFSpec:
                        return None
                    self._open_input()
                raw = self._raw
                piece = raw.peek_run()
                if piece is None:
                    if not raw.exhausted:
                        return None
                    self._finish_input()
                    continue
                frames, times = piece.frames, piece.times
                identifier = frames.identifier
                first, last = int(times[0]), int(times[-1])
                built = None
                if self._last_selected_time is None or Decimal(f'{first}e-9') >= self._last_selected_time:
                    built = self._layouts(frames.channel.astype(np.int64) - 1, (identifier & np.uint32(EXTENDED_BIT - 1)).astype(np.int64),
                                          identifier >= EXTENDED_BIT, frames.kind == KIND_REMOTE, frames.length.astype(np.int64),
                                          lambda members: frames.data[members],
                                          lambda member: raw.run_frame(piece, member), np, _typed, frames.kind == KIND_FD)
                if built is None:
                    raw.leave_run()
                    return None
                layouts, rows, columns, decoded = built
                raw.commit_run()
                self.count = self._completed_count + raw.count
                self._mdf_observation()
                if self.anchor_ns is None and raw.anchor_ns is not None:
                    self.anchor_ns, self.anchor_has_fraction = raw.anchor_ns, raw.anchor_has_fraction
                self._last_selected_time = Decimal(f'{last}e-9')
                if self.first_order_time is None:
                    self.first_order_time = Decimal(f'{first}e-9')
                self.decode_calls += decoded
                self.retained_count += len(times)
                sequences = piece.rows.astype(np.int64)
                if not raw_sequence:
                    sequences = sequences + self._completed_count
                return CANColumnChunk(times, None, sequences, layouts, rows, columns)
            return None
        except BaseException as error:
            self._failed = True
            _cleanup_owner(self, error, 'text_can_cleanup_owner', 'text CAN reading')
            raise

    def _csv_columns(self, raw: 'CANCSVRead', raw_sequence: bool):
        """把原始报文CSV里下一段要交出的行整段解码成一个列块（PERF-ROUND3-01/G4），不为每一行建记录。

        参数: raw为当前的原始报文CSV读取器；raw_sequence含义同block_columns。
        返回: CANColumnChunk（至少一行）；现在不能整段处理时为None，调用方照常逐条next。
        异常: CANTextError为本文件第一行早于上一文件最后一行、或这一段第一行早于上一条交付的目标帧（文字与逐条读取相同）；
            读下一块时读取器的原错误。
        启用条件见_csv_blocks，且读取器是限定了ID的整批解析（只交出指定ID，或按ID跳行）。
        按ID跳行时别的通道上同ID的行照常交付、不带值，与逐条读取相同。
        一段里有逐条解码会报错或要特别处理的情况（数据长度与DBC不符、同一绑定对上多种帧型）时，这一段改为逐条交出。
        """
        if not self._csv_blocks(raw):
            return None
        import numpy as np
        from ..execution.can_columns import CANColumnChunk, _typed
        try:
            piece = raw.peek_run()
            if piece is None:
                return None
            block, part, times, extended, base_line, base_count = piece
            built = self._layouts(block.channel[part], block.identifier[part], extended[part] == 1, np.zeros(len(part), dtype=bool),
                                  block.size[part], lambda members: block.data[part[members]],
                                  lambda member: raw.run_frame(piece, member), np, _typed)
            if built is None:
                raw.leave_run()
                return None
            layouts, rows, columns, decoded = built
            raw.commit_run()
            # 以下各步与逐条读取时每条记录之后的更新相同：来源时间范围、帧数、分卷交界与目标帧的时间先后。
            first, last = int(times[0]), int(times[-1])
            self.first_ns = first if self.first_ns is None else min(self.first_ns, first)
            self.last_ns = last if self.last_ns is None else max(self.last_ns, last)
            self.count = self._completed_count + raw.count
            self._csv_observation(False)
            current = Decimal(f'{first}e-9')
            if self._last_selected_time is not None and current < self._last_selected_time:
                raise CANTextError(raw.spec.path, base_line + int(part[0]) + 1, boundary_message(
                    self._last_selected_time, current, relative=False, name=raw.spec.path.name, current_anchor=None,
                    first_anchor=self.anchor_ns, current_fraction=False))
            self._last_selected_time = Decimal(f'{last}e-9')
            if self.first_order_time is None:
                self.first_order_time = current
            self.decode_calls += decoded
            self.retained_count += len(times)
            sequences = base_count + part.astype(np.int64)
            if not raw_sequence:
                sequences = sequences + self._completed_count
            return CANColumnChunk(times, None, sequences, layouts, rows, columns)
        except StopIteration:
            raise
        except BaseException as error:
            self._failed = True
            _cleanup_owner(self,error,'text_can_cleanup_owner','text CAN reading')
            raise

    def _blf_observation(self):
        """接收BLF投影前已核的范围和顺序事实。参数: 无。返回: None。异常: 无。

        文件尾部只有无关帧时也更新来源结束；这些事实不能当成已消费水位。
        """
        if isinstance(self._raw,BLFRead) and self._raw.first_ns is not None:
            self.first_ns=self._raw.first_ns if self.first_ns is None else min(self.first_ns,self._raw.first_ns)
            self.last_ns=self._raw.last_ns if self.last_ns is None else max(self.last_ns,self._raw.last_ns)
            if self._time_frame_ids is None:
                if self.first_order_time is None and self._raw.first_order_ns is not None:
                    self.first_order_time=Decimal(f'{self._raw.first_order_ns}e-9')
                # EOF或当前记录之后的全来源时间，不在当前记录检查之前前移比较点；只有文件读完时才用得到这个值，平时不构造。
                if self._raw.closed and self._raw.last_order_ns is not None:
                    self._last_selected_time=Decimal(f'{self._raw.last_order_ns}e-9')
    def _asc_observation(self) -> None:
        """接收“只交出指定报文”的ASC读取器按全部帧统计的最早、最晚时间。参数: 无。返回: None。异常: 无。

        这种读取器不为用不到的报文建记录（PERF-ROUND3-01），来源的时间范围要从它那里取；文件尾部只有无关帧时也更新来源结束。
        逐行读取的ASC读取器不提供这两个值，这里什么也不做。
        """
        if isinstance(self._raw, ASCRead) and self._raw.first_ns is not None:
            self.first_ns = self._raw.first_ns if self.first_ns is None else min(self.first_ns, self._raw.first_ns)
            self.last_ns = self._raw.last_ns if self.last_ns is None else max(self.last_ns, self._raw.last_ns)

    def _mdf_observation(self) -> None:
        """接收MF4读取器按全部帧统计的最早、最晚时间，以及没有限定ID时文件之间的先后。参数: 无。返回: None。异常: 无。"""
        raw = self._raw
        if type(raw) is not MDFRead or raw.first_ns is None:
            return
        self.first_ns = raw.first_ns if self.first_ns is None else min(self.first_ns, raw.first_ns)
        self.last_ns = raw.last_ns if self.last_ns is None else max(self.last_ns, raw.last_ns)
        if self._time_frame_ids is None:
            if self.first_order_time is None:
                self.first_order_time = Decimal(f'{raw.first_ns}e-9')
            # 与BLF相同：文件读完才把比较点推进到它的最后一帧，下一个文件的帧不能更早。
            if raw.exhausted:
                self._last_selected_time = Decimal(f'{raw.last_ns}e-9')

    def _csv_observation(self, finished: bool) -> None:
        """接收“只交出指定ID”的CSV读取器按全部行统计的事实。参数: finished为这个文件是否已读完。返回: None。
        异常: CANTextError为本文件第一行早于上一文件最后一行（文字与逐条交付全部帧时相同）。

        这种读取器不为无关报文建记录，所以来源的最早、最晚时间要从它那里取；分卷交界的时间先后也按它实际解析了的行核对
        （input_check为full时是全部行；为auto时是目标行与每块首末行，文件的第一行与最后一行总在其中）：
        每个文件第一次有统计时，拿它第一行的时间与上一文件最后一行比较；文件读完时，把比较点推进到它的最后一行。
        """
        raw = self._raw
        if type(raw) is not CANCSVRead or raw._emit is None or raw.first_ns is None:
            return
        self.first_ns = raw.first_ns if self.first_ns is None else min(self.first_ns,raw.first_ns)
        self.last_ns = raw.last_ns if self.last_ns is None else max(self.last_ns,raw.last_ns)
        if self._csv_file is not raw:
            self._csv_file = raw
            current = Decimal(f'{raw.first_ns}e-9')
            if self._csv_last is not None and current < self._csv_last:
                raise CANTextError(raw.spec.path,raw.first_line,boundary_message(self._csv_last,current,relative=False,
                    name=raw.spec.path.name,current_anchor=None,first_anchor=self.anchor_ns,current_fraction=False))
            if self.first_order_time is None or current < self.first_order_time:
                self.first_order_time = current
        if finished:
            self._csv_last = Decimal(f'{raw.last_ns}e-9')
            if self._last_selected_time is None or self._csv_last > self._last_selected_time:
                self._last_selected_time = self._csv_last

    def close(self):
        """关闭自有解析器及DBC状态，可重试。参数: 无。返回: None。异常: 原关闭/预算错误。
        """
        if self._closed:
            return
        self._closing = True
        # 子文件真实关闭后才撤责任；持续失败仍由本owner保留引用。
        if self._raw is not None:
            self._raw.close()
            self._raw = None
        self._db = self._metadata = self._binding_resolver = None
        self._field_keys = self._known_field_keys = None
        self._time_frame_ids = None
        self._last_selected_time = None
        _release_owned_ram(self,self._dbc_cost,'_dbc_cost')
        _release_owned_ram(self,self._metadata_cost,'_metadata_cost')
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost')
        self._closed = True

    def __enter__(self):
        """建立显式资源上下文。参数: 无。返回: self。异常: 无。
        """
        return self

    def __exit__(self, exception_type, error, traceback):
        """保原业务错误并收尾。参数: exception_type/error/traceback异常上下文。返回: False。异常: 正常退出时的关闭错误。
        """
        if error is None:
            self.close()
        else:
            _cleanup_owner(self,error,'text_can_cleanup_owner','text CAN context')
        return False


def pack_text_records(definition, records, session_id, backend):
    """把有限已解码原帧交给现有数值核心，不再次解码或重复DBC缩放。

    参数: definition为SignalDefinition；records为有限DecodedCANRecord tuple；session_id会话；backend为reference/numpy。
    返回: SignalSeries，保精确纳秒、同刻原序号和CANTextSourceRef；调用方负责批次数组的长期预算。
    异常: 来源/声明/记录类型不符，或既有pack_decoded类型、数值转换错误。
    """
    if type(definition) is not SignalDefinition or type(records) is not tuple or any(type(item) is not DecodedCANRecord for item in records):
        raise TypeError('Text CAN normalization needs definitions and a finite tuple of decoded records')
    require_identifier(session_id,'text_can.session_id')
    samples,refs = [],[]
    for record in records:
        if record.source != definition.source:
            raise ValueError('A text CAN record does not match the signal source')
        # 未选中帧无该字段，不制造更新；匹配报文实际缺值则None更新，覆盖旧值。
        values = dict(record.values)
        if definition.field not in values:
            continue
        raw = record.raw
        samples.append((raw.time_ns,record.sequence,values[definition.field]))
        refs.append(CANTextSourceRef(session_id,record.source,definition.field,str(raw.path),
            raw.parser_version,raw.line_number,record.input_index,raw.sequence,record.sequence,
            raw.raw_time,raw.time_quantized))
    return pack_decoded(definition,tuple(samples),tuple(refs),backend)
