"""按需读取一个来源并提供完整同刻组，供多来源按时间合并。

原始报文沿共同解码更新，解析数据沿既有SignalBatch。每次只保一个读取批
及尚未消费的同刻组，所有缓存逐笔付费；不建立磁盘历史或重复扫描输入。
"""

import os
from collections import deque
from ..planning.export_options import signal_outputs
from ..results.errors import AnalysisError, ResultClosedError
from ..results.spool import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..sources.can_spec import can_field_from_key
from ..sources.mdf_signal import MDFSignalAdapter
from ..sources.models import ReadRequest
from .history import _metadata_bytes
from .raw_signal_groups import RawSignalGroups
from .batch_signal_groups import BatchSignalGroups
from .text_can_reader import BudgetedTextCANSourceAdapter
from .memory_reader import BudgetedMemorySourceAdapter
from .csv_reader import BudgetedSignalCSVSourceAdapter
from .frame_capture import FrameDBCContext
from ..sources.frame_kinds import CAN_SOURCES


# 原始报文来源是否按列块读取并按块归组（PERF-COL-01）。为False时全部走逐条路径，供同一份代码上的
# 新旧结果对照和出现疑问时回退使用；不是用户配置项。导入时读一次内部环境变量
# CHRONAXIS_COLUMN_BLOCKS（值为0表示关闭），测试启动的子进程因此与主进程走同一条路径。
COLUMN_BLOCKS = os.environ.get('CHRONAXIS_COLUMN_BLOCKS', '1') != '0'
# 逐消息计算按列处理的开关（PERF-ROUND3-01）：设为0时逐条交付更新，用于对照与排查。
MESSAGE_COLUMNS = os.environ.get('CHRONAXIS_MESSAGE_COLUMNS', '1') != '0'


def _queued_group_cost(sample_count):
    """返回现有待消费时间组费用，同时供 CSV 判断可交接的批容量。

    参数: sample_count 为组内样本数。返回: 字节估算。异常: 输入由内部计数保证。
    """
    return 4096 + sample_count * 8192


class RecordSourceCursor:
    """拥有来源、实际游标、同刻归组与已付费前瞻队列。"""

    def __init__(self, plan, source, definitions, values, clocks, budget, work_dir, *,
                 group_names=None, message_consumer=None, message_keys=(), observe_bounds=False, retain_frames=False, requirements=None,
                 message_columns: 'Callable | None' = None, side_names: frozenset = frozenset()):
        """建立所需来源，原始报文只初始化一次DBC，不读首帧。

        参数: 原计划/来源、该来源定义、数值和驱动别名集合、预算、专用新路径。
            retain_frames仅原帧导出请求时移交同次原帧仓；
            observe_bounds为无信号常量计算收集实际范围；group_names只含时序计算依赖；message_consumer/keys为实际逐消息消费者及定位。
            message_columns为逐消息计算的按列接收者callable(列块, 报文投影)；给出且本来源没有别的消费者时，
            读取按列块交付，不逐条建更新对象（PERF-ROUND3-01）。
            side_names (frozenset): definitions里只为报告的曲线多读的信号名（HTML-REPORT-01/E2）；它们不影响来源的观测范围与读取提示。
        返回: 游标owner。异常: 原构造错误，恢复入口record_source_cleanup_owner。
        """
        self._budget = budget
        self.source_name = source.name
        self.frame_format_notices = ()
        self.worker_process_count = 0  # 本来源实际启动的文件工作进程数，非CAN或串行读取为0。
        self.file_facts = ()  # 各输入文件的(帧数, 最早, 最晚)，读完后才有；不是报文文件的来源没有（HTML-REPORT-01/C3）。
        self._definitions = definitions
        self.side_names = side_names
        self._held_cost = self._fixed_cost = self._queue_cost = 0
        self._adapter = self._read = self._groups = self._pending = None
        self._queue = self._current = self.metadata = None
        self._current_cost = 0
        self._closed = self._closing = self._failed = self._finished = self._saw_eof = False
        self._reading_started = False
        self._raw = source.source_type in CAN_SOURCES
        self._message_consumer = message_consumer
        self._observe_bounds=observe_bounds
        self._retain_frames=retain_frames
        self._raw_store=self._message_store=self._dbc_context=None
        self._read_identity=None
        self.source_kind=source.source_type
        self._capture_messages=False
        self.column_blocks=False  # 本来源是否实际按列块读取；供测试和诊断核对走了哪条路径。
        self.message_columns=False  # 本来源的逐消息计算是否按列块处理；供测试核对走了哪条路径。
        self._message_columns=message_columns
        # 会话级按列驱动接管后，列块不再交给归组生成时间组，而是整段交给这个接收者（PERF-COL-01阶段B）。
        self._column_sink=None
        # 信号表、内存来源交来的是已归一化的整批信号列；按列驱动接管后，整批交给这个接收者（阶段D）。
        self.series_blocks=False
        self._series_sink=None
        self._memory_first=(source.config.rows[0].time_ns+source.config.offset_ns
                            if observe_bounds and source.source_type=="memory" and source.config.rows else None)
        self.observed_start = self.observed_end = None
        try:
            # 只为曲线多读的信号的声明由取数对象登记（curve_capture），不占分析的预算。
            _reserve_owned_ram(self, 131072 + 32*_metadata_bytes(self._counted(definitions)), '_fixed_cost')
            self._queue = deque()
            grouped = definitions if group_names is None else tuple(item for item in definitions if item.name in group_names)
            if grouped:
                self._groups = self._new(RawSignalGroups if self._raw else BatchSignalGroups,
                    'raw_groups_cleanup_owner' if self._raw else 'batch_groups_cleanup_owner',
                    budget, grouped, plan.dataset.session_id, self._enqueue, counted=self._counted(grouped),
                    **({'backend': plan.execution.backend,
                        'clock_only':tuple(item.name for item in grouped if item.name in clocks-values)} if self._raw else {}))
                # 非原始报文来源只有归组这一个消费者，信号批可以整批交给按列驱动。
                self.series_blocks=COLUMN_BLOCKS and not self._raw
            options = dict(backend=plan.execution.backend)
            if self._raw:
                output=plan.outputs.can_frames
                if retain_frames and output is not None and output.resampling is not None:
                    self._dbc_context=self._new(FrameDBCContext,'frame_dbc_cleanup_owner',
                        source.config.dbc_path,output.rules,budget,cycle_periods=output.resampling.period_ns is None,integrity=plan.diagnostics.integrity)
                selected = {item.name: item for item in definitions}
                cycles = tuple(dict.fromkeys(can_field_from_key(selected[choice.driver].field)
                    for _, choice in plan.intervals.resolved
                    if choice.mode == 'dbc' and choice.driver in selected))
                cycles = tuple(dict.fromkeys((*cycles, *(can_field_from_key(item.field)
                    for item in definitions if item.valid_for_ns is None))))
                for output in (item for _,item in signal_outputs(plan.outputs) if item.period_driver in selected):
                    cycles=tuple(dict.fromkeys((*cycles,can_field_from_key(selected[output.period_driver].field))))
                fields = tuple(dict.fromkeys(can_field_from_key(item.field) for item in definitions if item.name in clocks))
                keys = tuple(dict.fromkeys((*message_keys,
                    *((f.channel, f.frame_id, f.is_extended, f.is_fd) for f in fields))))
                options.update(work_dir=work_dir, retain_raw_frames=retain_frames, cycle_fields=cycles, metadata_fields=fields,
                    message_keys=keys, message_consumer=self._consume_message)
                # 按块读取的适用条件：只有归组这一个消费者（没有逐消息消费者），不保存原帧，未开启完整性核对。
                # 其余情况保持逐条路径，行为与原来完全相同。
                if (COLUMN_BLOCKS and self._groups is not None and message_consumer is None
                        and not retain_frames and not plan.diagnostics.integrity):
                    options['column_consumer']=self._consume_columns
                    self.column_blocks=True
                elif (COLUMN_BLOCKS and MESSAGE_COLUMNS and self._groups is None and message_columns is not None
                        and message_consumer is not None and not retain_frames and not plan.diagnostics.integrity):
                    # 只有逐消息计算这一类消费者：同一次解码的结果按列块整段交给逐消息累计器。
                    options['column_consumer']=self._consume_message_columns
                    self.message_columns=True
                files = source.config.input_paths if source.source_type=='can_blf' else source.config.inputs
                # 进程数是上限；单文件或上限1的接续在宿主内读取，解码政策单独传递。
                parallel = min(plan.execution.process_count,len(files)) > 1 or getattr(source.config,'file_merge','concatenate') == 'time_order'
                factory, recovery = BudgetedTextCANSourceAdapter, 'text_can_source_cleanup_owner'
                options['integrity']=plan.diagnostics.integrity
                options['trace']=False
                if self._dbc_context is not None:
                    options['database_context']=self._dbc_context
                if source.source_type == 'can_blf':
                    full = (source.config.input_check == 'full' or source.config.decode_scope == 'all') if requirements is None else requirements.input_check=='full'
                    scope = requirements.time_scope if requirements is not None else ('source' if full or grouped or observe_bounds or retain_frames else 'selected' if plan.dataset.domain is not None else 'none')
                    if source.config.file_merge=='time_order':
                        scope='source' if scope=='source' else 'selected'
                    # 低层调用可不传requirements，沿既有值、时钟和导出声明推导目标ID。
                    decode_ids = (requirements.decode_frame_ids if requirements is not None else tuple(sorted(
                        {can_field_from_key(item.field).frame_id for item in definitions if item.name in values}
                        | {key[1] for key in keys}
                        | {field.frame_id for field in (() if self._dbc_context is None else self._dbc_context.extra_fields)})))
                    options['blf_time_scope']=scope
                    options['legacy_blf_decode']=source.config.decode_policy=='legacy'
                    if not parallel:
                        options['serial_blf_policy']=source.config.decode_scope
                    if scope!='source':
                        options['time_frame_ids']=decode_ids
                    if not retain_frames:
                        if source.config.decode_scope=='all':
                            if not parallel:
                                # 串行all完成全部解码/值检查后，才按旧ID范围交付；并行保持原政策。
                                options['post_decode_frame_ids']=decode_ids
                        else:
                            options['emit_frame_ids']=decode_ids
                else:
                    if (requirements is not None and requirements.input_check == 'auto'
                            and source.source_type in ('can_asc','asc_or_blf') and not retain_frames):
                        options['time_frame_ids'] = requirements.decode_frame_ids
                    if (requirements is not None and requirements.input_check == 'auto'
                            and requirements.time_scope != 'source' and not retain_frames):
                        options['selected_ids'] = requirements.decode_frame_ids
                    # 多进程读取只传输要用到的报文；原始报文CSV只能单进程读取，同样只把要用到的报文交给解码与计算
                    # （FIX-CSV-01）。来源的时间范围仍按整个文件的首末统计；input_check为full时全部行的写法与时间先后仍由读取器核对，
                    # 为auto时用不到的行只读报文ID，其中的写法错误与时间回退不再报出（PERF-ROUND3-01/G4）。
                    # 含BLF文件的asc_or_blf来源单进程按先后读时同样只交出要用到的报文（VOLUME-JOIN-01）：BLF读取器对其余帧
                    # 只用读取库给出的秒数更新来源首末与先后，不再逐帧精确换算时间、建完整记录；与按时间排、多进程读取用同一读取设置。
                    # MF4相同：用不到的帧只计数，不建记录。
                    from ..sources.blf import BLFSpec
                    from ..sources.mdf_spec import MDFSpec
                    serial_blf = any(type(item) in (BLFSpec, MDFSpec) for item in files)
                    if ((parallel or serial_blf or source.source_type == 'raw_can_csv' and 'selected_ids' not in options)
                            and not retain_frames and requirements is not None):
                        options['emit_frame_ids']=requirements.decode_frame_ids
                if parallel:
                    options['process_count']=plan.execution.process_count
                adapter_definitions = tuple(item for item in definitions if item.name in values)
                names = ()
            else:
                factory, recovery = {'memory': (BudgetedMemorySourceAdapter, 'memory_source_cleanup_owner'),
                    'signal_csv': (BudgetedSignalCSVSourceAdapter, 'csv_source_cleanup_owner'),
                    'signal_mdf': (MDFSignalAdapter, 'mdf_source_cleanup_owner')}[source.source_type]
                adapter_definitions = definitions
                names = tuple(item.name for item in definitions)
                options.update(clock_only=tuple(item.name for item in definitions if item.name in clocks-values),
                               retain_original=False)
                if source.source_type == 'signal_csv':
                    # 单批可出现每样本一个时间组；给接收队列留出空间，实际费用仍由队列自己预约。
                    options['consumer_sample_bytes'] = _queued_group_cost(1)
            config=source.config
            # 公共原帧来源统一使用同次文本原帧仓；旧低层仓仍由其独立API管理。
            self.legacy_frame_storage = False
            if self._raw and source.source_type=='can_blf':
                from ..sources.text_can_spec import CANTextSpec
                from ..sources.blf import BLFSpec
                config=CANTextSpec(config.name,tuple(BLFSpec(p,config.offset_ns,config.timezone_offset_minutes) for p in config.input_paths),
                    config.dbc_path,config.channel,config.timebase,config.decode_policy,
                    'full' if config.decode_scope=='all' else config.input_check,config.file_merge)
            self._adapter = self._new(factory, recovery, budget, config,
                                      plan.dataset.session_id, adapter_definitions, **options)
            self._read = self._adapter.iter_batches(ReadRequest(plan.dataset.session_id, names,
                None if plan.dataset.domain is None else plan.dataset.domain.start_ns,
                None if plan.dataset.domain is None else plan.dataset.domain.end_ns, plan.execution.batch_rows),
                **({"observe_bounds":True} if source.source_type=="signal_csv" and observe_bounds else {}))
            if self._raw:
                self.metadata = self._read.prepare_metadata()
                if self._groups is not None:
                    self._groups.configure_metadata(self.metadata['fields'])
                self._read_identity=self._read.identity
        except BaseException as error:
            _cleanup_owner(self, error, 'record_source_cleanup_owner', 'record stream source setup')
            raise
        finally:
            definitions = adapter_definitions = selected = fields = options = values = clocks = None

    def _consume_message(self, update):
        """同次解码先交逐消息消费者，再按需归组。参数: update。返回: None。异常: 原消费错误。"""
        try:
            if self._message_consumer is not None:
                self._message_consumer(update)
            if self._groups is not None:
                self._groups.consume(update)
        finally:
            update = None

    def _consume_message_columns(self, chunk: 'CANColumnChunk', projection: 'CANUpdateProjection'):
        """按块读取时把一段列块交给逐消息计算。参数: chunk为列块；projection为本次读取的报文投影。返回: None。异常: 原计算错误。"""
        try:
            self._message_columns(chunk, projection)
        finally:
            chunk = None

    def _consume_columns(self, chunk, projection):
        """按块读取时把一段列块交给归组。参数: chunk为列块，projection为本次读取的报文投影。返回: None。异常: 原归组错误。"""
        try:
            if self._column_sink is not None:
                self._column_sink(chunk, projection)
            else:
                self._groups.consume_columns(chunk, projection)
        finally:
            chunk = None

    def attach_column_sink(self, sink):
        """首次读取前把列块改交给会话级按列驱动。

        参数: sink为callable(chunk, projection)，在读取回调中同步调用。返回: None。
        异常: ResultClosedError为本来源不是按块读取、已经开始读取或已关闭。
        接管后本游标不再产生时间组，调用方改用read_step推进读取。
        """
        if not self.column_blocks or self._reading_started or self._closed or self._failed:
            raise ResultClosedError('Column blocks can only be taken over before the first read of a block source')
        self._column_sink = sink

    def attach_series_sink(self, sink):
        """首次读取前把信号批改交给会话级按列驱动。

        参数: sink为callable(batch)，每读到一批SignalBatch同步调用一次。返回: None。
        异常: ResultClosedError为本来源不是信号批来源、已经开始读取或已关闭。
        接管后本游标不再产生时间组，调用方改用read_step推进读取。
        """
        if not self.series_blocks or self._reading_started or self._closed or self._failed:
            raise ResultClosedError('Signal batches can only be taken over before the first read of a batch source')
        self._series_sink = sink

    def read_step(self):
        """推进一次读取：取一批输入（列块在回调中交给接收者），或在输入结束时完成收尾。

        参数: 无。返回: bool，False表示输入已经真正结束且来源已关闭。
        异常: 原输入、预算错误；失败后只清理。只在attach_column_sink或attach_series_sink之后使用。
        """
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('The record stream source is closed or failed')
        self._reading_started = True
        try:
            if not self._finished:
                self._read_next()
            return not self._finished
        except BaseException as error:
            self._failed = True
            error.record_source_cleanup_owner = self
            raise

    def _attach_raw_groups(self, definitions: tuple, session_id: str, backend: str) -> None:
        """候选绑定不适用时，在同一游标首帧前建立普通归组。

        参数: 本次实际所需定义、会话和明确后端。返回: None。异常: 已开始读取或构造错误。
        只用于无纯时钟/导出的直接积分候选；复用已加载DBC，不重开适配器。
        """
        if not self._raw or self._reading_started or self._groups is not None or self._closed or self._failed:
            raise ResultClosedError('Normal grouping can only be added before the first read of a raw source')
        self._groups = self._new(RawSignalGroups, 'raw_groups_cleanup_owner',
            self._budget, definitions, session_id, self._enqueue, backend=backend)
        self._groups.configure_metadata(self.metadata['fields'])

    def _refresh_observed_bounds(self) -> None:
        """同步消息回调中取得同次读取已见范围。参数: 无。返回: None。异常: 原读取状态错误。

        不主动读下一条；EOF关闭后保留原游标已经记录的最终范围。
        """
        if self._raw and self._read is not None:
            self.observed_start, self.observed_end = self._read.observed_bounds

    def _new(self, factory, recovery, *args, **kwargs):
        """接实际未返回的子owner。参数: 工厂/属性/参数。返回: owner。异常: 原错。"""
        try:
            return factory(*args, **kwargs)
        except BaseException as error:
            self._pending = getattr(error, recovery, None)
            raise

    def _enqueue(self, group):
        """在上游释放组费用前接管必要组。参数: 完整组。返回: None。异常: 预算/取消。"""
        try:
            cost = _queued_group_cost(len(group.samples))
            _reserve_owned_ram(self, cost, '_queue_cost')
            self._queue.append((group, cost))
        finally:
            group = None

    def peek(self):
        """读取到下一个完整组或真实EOF，返回借用组。

        参数: 无。返回: DecodedTimeGroup或EOF的None。异常: 原输入/预算错误；失败后只清理。
        """
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('The record stream source is closed or failed')
        self._reading_started = True
        try:
            while self._current is None and not self._queue and not self._finished:
                self._read_next()
            if self._current is None and self._queue:
                self._current, self._current_cost = self._queue.popleft()
            return self._current
        except BaseException as error:
            self._failed = True
            error.record_source_cleanup_owner = self
            raise

    def _read_next(self):
        """向读取器要下一批；输入结束时取下观测范围、关闭读取器并让归组交付末组。

        参数: 无。返回: None；结束时把_finished置为True。
        异常: 原输入、预算错误，或来源没有交付真实完整EOF；由调用方标记失败。
        peek与read_step共用这一步，两条路径的读取、范围更新和收尾完全相同。
        """
        batch = None
        try:
            try:
                batch = next(self._read)
            except StopIteration:
                if (self._raw and not self._read.exhausted) or not self._raw and not self._saw_eof:
                    raise AnalysisError('The source did not deliver a real complete end of file')
                if self._raw:
                    observed = self._read.observation
                    self.observed_start, self.observed_end = observed.first_ns, observed.last_ns
                    # 读取器关闭前取下实际启动数，供运行清单汇总。
                    self.worker_process_count = getattr(self._read, 'worker_process_count', 0)
                    self.file_facts = getattr(self._read, 'file_facts', ())
                    self._retain_frame_notices()
                if self._retain_frames:
                    self._read.take_raw_store(self,'_raw_store')
                if self._capture_messages:
                    self._read.take_message_store(self,'_message_store')
                self.metadata = None
                self._close_slot('_read')
                self._close_slot('_adapter')
                if self._groups is not None:
                    self._groups.finish()
                self._finished = True
                return
            self._saw_eof = batch.source_eof
            if self._raw:
                self.observed_start,self.observed_end = self._read.observed_bounds
            if not self._raw:
                for column in batch.series.values():
                    # 只为曲线多读的信号不算数，否则分析的时间范围会因为画曲线而变长。
                    if len(column.time_ns) and column.name not in self.side_names:
                        first,last = int(column.time_ns[0]),int(column.time_ns[-1])
                        self.observed_start = first if self.observed_start is None else min(first,self.observed_start)
                        self.observed_end = last if self.observed_end is None else max(last,self.observed_end)
                # 测量信号文件交来的末端、首端是全部读到的信号的，多读了信号时改用上面逐列得到的；其余来源的末端是整个来源的最后一行，与读哪些信号无关。
                measured = self.side_names and self.source_kind == 'signal_mdf'
                if batch.observed_end_ns is not None and not measured:
                    self.observed_end = int(batch.observed_end_ns)
                if self._observe_bounds and not measured:
                    self.observed_start=(self._memory_first if self._memory_first is not None else
                        getattr(self._read,'observed_start',self.observed_start))
                if self._series_sink is not None:
                    self._series_sink(batch)
                elif self._groups is not None:
                    self._groups.consume(batch)
            elif batch.series:
                raise AnalysisError('A raw record stream should not build normal signal columns')
        finally:
            batch = column = observed = None

    def advance(self):
        """消费当前组并释放其费用，不主动读取下一组。参数: 无。返回: None。异常: 预算/取消。"""
        self._current = None
        cost, self._current_cost = self._current_cost, 0
        _release_owned_ram(self, cost, '_queue_cost')

    def _retain_frame_notices(self):
        """在同次真实EOF后保留已核DBC帧型提示，不借清单声明代替读取。

        参数: 无。返回: None。异常: 已核元数据不一致或预算失败；最高游标负责清理。
        只复制实际差异及原绑定，不保留完整READY、样本或历史仓。
        """
        from ..results.can_metadata import CANFrameFormatNotice
        facts = self._read.runtime_metadata['fields']
        notices = tuple(fact for fact in facts if 'frame_format_compatibility' in fact)
        projection = getattr(self._read, '_binding_projection', None)
        automatic = {} if projection is None else projection.compatibility_fields
        if not notices and not automatic:
            return
        _reserve_owned_ram(self, 8192 + 32 * _metadata_bytes((notices, self._counted(self._definitions))), '_fixed_cost')
        result = []
        for definition in self._definitions:
            if definition.name in self.side_names:
                continue
            field = can_field_from_key(definition.field)
            recorded = False
            for fact in notices:
                if field != type(field)(**fact['locator']):
                    continue
                notice = fact['frame_format_compatibility']
                extended = field.is_extended if field.is_extended is not None else automatic.get(field)
                if extended is None:
                    continue
                result.append(CANFrameFormatNotice(definition.name, field.channel,
                    field.signal, field.frame_id, extended, notice['dbc_is_fd'],
                    notice['requested_is_fd'], notice['code']))
                recorded = True
            if field in automatic and not recorded:
                result.append(CANFrameFormatNotice(definition.name, field.channel, field.signal,
                    field.frame_id, automatic[field], True, False, 'dbc_fd_classic_selector'))
        self.frame_format_notices = tuple(result)

    def _counted(self, definitions: tuple) -> tuple:
        """一组信号声明里计入分析预算的那些。参数: definitions (tuple): 信号声明。返回: 除去只为曲线多读的信号的tuple。异常: 无。"""
        return tuple(item for item in definitions if item.name not in self.side_names) if self.side_names else definitions

    @staticmethod
    def _require_closed(owner):
        """关闭未完成时保留槽。参数: 子owner。返回: None。异常: AnalysisError。"""
        if not (getattr(owner, 'closed', False) or getattr(owner, '_closed', False)) or getattr(owner, '_held_cost', 0):
            raise AnalysisError('Source resources are not closed or still hold memory')

    def _close_slot(self, slot):
        """成功关闭后才撤槽。参数: 槽名。返回: None。异常: 原关闭错。"""
        owner = getattr(self, slot)
        if owner is not None:
            owner.close()
            self._require_closed(owner)
            setattr(self, slot, None)

    def close(self):
        """按责任释放当前批/队列和输入；提前关闭不交付末组。

        参数: 无。返回: None。异常: 原关闭/预算错，可从同一owner重试。
        """
        if self._closed:
            return
        self._closing = True
        self._close_slot('_pending')
        self._close_slot('_read')
        self._close_slot('_adapter')
        self._close_slot('_groups')
        self._close_slot('_raw_store')
        self._close_slot('_message_store')
        self._close_slot('_dbc_context')
        self.metadata = self._current = self._queue = self._message_consumer = None
        self._definitions = self.frame_format_notices = ()
        _release_owned_ram(self, self._queue_cost, '_queue_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
