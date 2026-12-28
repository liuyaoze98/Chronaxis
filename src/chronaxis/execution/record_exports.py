"""只为显式导出接同次读取的帧或样本；复用既有writer和结果发布。

会话范围在真实EOF后确定；片段由窗口消费者直接交付，不复制片段表。
不再次读原日志或解码，默认精简导出不产生逐帧旁表。

原帧导出有两条路径（FIX-EXPORT-01）：
    直接导出: 来源是ASC、BLF或原始报文CSV文件（FIX-CSV-01）时采用；重采样也走这条路径
        （未知报文原样保留自FIX-EXPORT-02起，未知报文取最近邻自FIX-EXPORT-03起），开了完整性核对或追溯也走（FIX-EXPORT-03/A2）。
        分析读取不保留原帧，与没有请求导出时相同（开了追溯或完整性核对时，输入追溯表与运行清单里的输入诊断也与只分析时相同）；
        各份导出的范围先记下并预留序号，读取结束后由results.direct_frame_export直接读写文件字节，一趟写出全部范围（重采样读两趟）；
        开了完整性核对时各帧文件写完后回读算SHA-256，记入导出清单与导出索引。
        重采样要用的DBC在建立导出对象时就加载并核对规则，规则或DBC有错在读取来源之前报出。
    原有导出: 其余情况，以及直接导出遇到它不处理的内容（DirectExportUnsupported）时采用。来源游标保留原帧，逐帧交export_can_frames。
        从直接导出退回时，已写的内容全部丢弃，另建一个保留原帧的游标把来源重读一遍。重采样的数据有问题时直接导出
        自己报出与原有导出相同的错误，不退回（FIX-EXPORT-03）。
direct_frame_source()判断一份计划能否走直接导出；DIRECT_EXPORT_ENABLED为False时一律走原有导出，供同一输入对照两条路径。
按信号改写（CAN-TOOLS-03/C2）: 原帧导出写了edits时，分析读取期间记下when用到的规则的每次活动（event，起止与计算项scope: {rule}相同，
    时刻型事件只取那一刻）与窗口的各个片段（segment），写出时换成每条改写的时间范围，交给直接导出（FrameEditSet.apply_batch）
    或原有导出（FrameEditSet.apply_frame）。条件按原文件的值计算，改写只作用于写出的帧。原有导出这时把各份导出留到seal()再写，
    保证写出时全部活动与片段都已知道；直接导出本来就在seal()写。
    改写写from时（CAN-TOOLS-04/D2），会话把读取时记下的各个名字的值（execution.record_edit_values）放进edit_values，写出时按分析时间查。
"""
from ..core.models import Interval
from ..planning.export_options import signal_outputs
from ..results.direct_frame_export import DirectRange, export_frames_directly
from ..results.direct_frames import DirectExportUnsupported
from ..results.direct_rebuild import DirectResampling
from .frame_capture import FrameDBCContext
from .record_signal_export import RecordSignalExport
from .legacy_frame_samples import LegacyFrameSamples
from ..results.frame_rebuild import FrameRebuildRead
from ..results.artifact_exports import ArtifactExportStore
from ..results.frame_exports import export_can_frames
from ..results.errors import ResultClosedError
from ..results.budget import _reserve_owned_ram,_release_owned_ram,_cleanup_owner


DIRECT_EXPORT_ENABLED = True  # False时原帧导出一律走原有路径；测试用它让同一输入分别走两条路径。
_PENDING_COST = 512  # 一份待写出的导出范围在内存里的记账数额（字节）。


class DirectFrameSource:
    """直接导出要用的声明：option为计划里的原帧导出项（CANFramesOutput）；files为该来源各文件的读取声明（ASCSpec或BLFSpec，
    与分析读取所用的相同）；file_merge为'concatenate'或'time_order'；fallback为无参数的可调用对象，
    调用后建立一个保留原帧、尚未读取的来源游标（RecordSourceCursor），供退回原有导出时重读来源。"""

    __slots__ = ('option', 'files', 'file_merge', 'fallback')

    def __init__(self, option, files, file_merge, fallback=None):
        """保存各项。参数: 见类说明。返回: None。异常: 无。"""
        self.option, self.files, self.file_merge, self.fallback = option, files, file_merge, fallback


def direct_frame_source(plan: 'AnalysisPlan') -> 'DirectFrameSource | None':
    """判断计划里的原帧导出能否走直接导出，并取出它要读的文件。

    参数: plan为已经确定文件合并方式的AnalysisPlan。
    返回: DirectFrameSource（fallback尚未填写），不适用时为None。异常: 无；不读任何文件。
    适用条件: 有原帧导出；来源是ASC、BLF或MF4文件，或全部是原始报文CSV文件；文件合并方式已确定为concatenate或time_order。
        开了完整性核对或追溯也适用（FIX-EXPORT-03/A2）。DIRECT_EXPORT_ENABLED为False时一律不适用。
    """
    from ..sources.asc import ASCSpec
    from ..sources.blf import BLFSpec
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.mdf import MDFSpec
    from ..sources.raw_csv import CANCSVSpec
    from ..sources.text_can_spec import CANTextSpec
    option = plan.outputs.can_frames
    # 开了完整性核对或追溯也走直接导出（FIX-EXPORT-03/A2，BUG-TRACE-001用户定为“与只分析时一致”）：分析读取不保留原帧，
    # ASC来源的原记录序号只数参与计算的报文，输入追溯表里的“原记录序号”与运行清单里输入诊断的摘要都与只分析、不导出时相同；
    # 原有导出要保留原帧，序号数全部报文，这两样与它不同。帧文件的摘要由直接导出写完后回读算出（integrity参数）。
    if not DIRECT_EXPORT_ENABLED or option is None:
        return None
    config = next(source.config for source in plan.sources if source.name == option.source)
    if isinstance(config, LegacyCANSpec):
        # 与来源游标为这种来源建立的逐文件声明相同：整个来源共用一个偏移与时区。
        files = tuple(BLFSpec(path, config.offset_ns, config.timezone_offset_minutes) for path in config.input_paths)
    elif isinstance(config, CANTextSpec) and (all(type(item) in (ASCSpec, BLFSpec, MDFSpec) for item in config.inputs)
                                              or all(type(item) is CANCSVSpec for item in config.inputs)):
        files = config.inputs
    else:
        return None
    if config.file_merge not in ('concatenate', 'time_order'):
        return None
    return DirectFrameSource(option, files, config.file_merge)


def split_frame_export(plan, requirements=None):
    """原帧导出能走直接导出、且分出去不改变分析所见的观测范围时，给出去掉原帧导出的分析计划。

    参数: plan为已经确定文件合并方式的AnalysisPlan；requirements为plan的读取需求，None时按plan收集。
    返回: None表示原帧导出保持原有路径（或计划没有原帧导出）；否则为
        (DirectFrameSource, 去掉原帧导出的分析计划, 分析计划的读取需求, 被导出来源在原计划里的读取需求)。
    异常: 原计划校验或需求收集错误；不读任何文件。
    运行时由RecordSessionCalculations按它把分析与导出分开；explain的静态来源执行声明也按它判断分析部分走哪条读取路径，
    两处因此看到同一份分析计划。
    只在分出去不改变分析所见的观测范围时返回分析计划：计划只有一个来源；或去掉导出后没有任何来源需要读取；
    或被导出的来源去掉导出后仍按整个来源观测时间；或用户显式写了dataset.domain（分析范围不随来源的首末时间变，FIX-EXPORT-03）。
    其余情况（多个来源、被导出的来源不参与任何计算、又没有写分析范围）保持原有路径：
    原有路径把被导出来源的首末时间计入了分析范围，分出去会改变其他来源的计算所见的范围。
    """
    direct = direct_frame_source(plan)
    if direct is None:
        return None
    from dataclasses import replace
    from ..planning.input_requirements import collect_input_requirements
    if requirements is None:
        requirements = collect_input_requirements(plan)
    analysis = replace(plan, outputs=replace(plan.outputs, can_frames=None))
    reduced = collect_input_requirements(analysis)
    name = direct.option.source
    before, after = requirements.for_source(name), reduced.for_source(name)
    if not (len(plan.sources) == 1 or not any(item.active for item in reduced.sources)
            or after.active and after.time_scope == before.time_scope or plan.dataset.domain_explicit):
        return None
    return direct, analysis, reduced, before


class RecordExports:
    """拥有导出索引、在线信号写出与当前帧游标；原帧仓由来源游标所有。

    direct不为None时原帧导出走直接导出：session()与segment()只记下范围并预留序号（_pending），seal()时一趟写出；
    _fallback为退回原有导出时自建的来源游标，由本对象关闭。直接导出做重采样时，_context是本对象加载并拥有的DBC上下文。
    """
    def __init__(self,plan,budget,path,cursors,*,direct=None):
        """建立仅显式请求的索引。参数: 计划/预算/新路径/借用来源；direct为DirectFrameSource，给出时原帧导出走直接导出，
        此时原帧导出项取direct.option（传入的计划可以已经去掉原帧导出）。返回: owner。异常: 原构造错。"""
        self._plan,self._budget,self._cursors=plan,budget,cursors
        self._held_cost=self._fixed_cost=self._pending_cost=0
        self._exports=self._reader=self._export_owner=self._rebuild=self._fallback=self._context=None
        self.signals=[]  # 信号导出：signal_csv、signal_mf4各一个RecordSignalExport，没要求的没有。
        self._closed=self._failed=self._finished=False
        self._direct=direct
        self._pending=[]
        # 按窗口导出时每个窗口已有的片段数，用来给文件名里的{n}编号（FRAME-CONVERT-01）。
        self._window_counts={}
        self.worker_process_count=0  # 退回原有导出时重读来源实际启动的文件工作进程数。
        self._option=plan.outputs.can_frames if direct is None else direct.option
        # 按信号改写（CAN-TOOLS-03/C2）：when用到的规则与窗口、读取期间记下的活动与片段、写出用的改写集合、留到seal()的原有导出。
        edits=self._option.edits if self._option is not None else ()
        self._edit_rules={item.when[1] for item in edits if item.when is not None and item.when[0]=='rule'}
        self._edit_windows={item.when[1] for item in edits if item.when is not None and item.when[0]=='window'}
        self._activities={name:[] for name in self._edit_rules}  # 规则名→[(起点, 终点)]；时刻型事件为(时刻, 时刻+1纳秒)。
        self._moments={name:0 for name in self._edit_rules}  # 规则名→其中时刻型事件的个数（摘要提醒用）。
        self._segments={name:[] for name in self._edit_windows}  # 窗口名→[(起点, 终点)]。
        self._edit_set=None  # 写出时建立的results.frame_edit.FrameEditSet；没有改写时为None。
        self.edit_values={}  # 改写的from用到的名字→查值的对象（record_edit_values.RecordEditValues.tracks），由会话在读取前放进来，归会话关闭。
        self._deferred=[]  # 原有导出有改写时留到seal()的各份导出：(实际范围, 片段, 是否含终点, 名字)。
        try:
            # 改写的取值表从计划编译起就在内存里，运行期间计入额度（CAN-TOOLS-04/D1，与转换命令相同）。
            _reserve_owned_ram(self,65536+sum(item.points.ram_bytes for item in edits if item.points is not None),'_fixed_cost')
            # 写成csv、mf4只有直接导出这一条路径（FIX-CSV-01、MF4-01）；不适用时在读文件之前就说明，不退到逐帧写出。
            if self._option is not None and self._option.spec.format in ('csv','mf4') and direct is None:
                raise ValueError(f'Exporting as {self._option.spec.format} only works when direct export applies: every exported source is an ASC, BLF, MF4 or raw frame CSV file, and exporting separately does not change the range the analysis sees (this does not hold when several sources are read together without dataset.domain); otherwise export asc or blf')
            # 按源文件分开写出（split: true）只有直接导出能做；逐帧导出不悄悄合成一个文件（EXPORT-SPLIT-01）。
            if self._option is not None and self._option.spec.split and direct is None:
                raise ValueError('Writing one file per source file (split: true) only works when direct export applies: every exported source is an ASC, BLF, MF4 or raw frame CSV file, and exporting separately does not change the range the analysis sees (this does not hold when several sources are read together without dataset.domain); otherwise remove split or set it to false to export the source files into one file')
            self._require_clock()
            if direct is not None and self._option.resampling is not None:
                # 直接导出的重采样自己加载DBC并核对规则（分析读取不再为导出加载它）；放在读取来源之前，规则有错尽早报出。
                config=next(source.config for source in plan.sources if source.name==self._option.source)
                try:
                    self._context=FrameDBCContext(config.dbc_path,self._option.rules,budget,
                        cycle_periods=self._option.resampling.period_ns is None,integrity=plan.diagnostics.integrity)
                except BaseException as error:
                    self._context=getattr(error,'frame_dbc_cleanup_owner',None);raise
            # 分开写出时一份导出登记源文件数个文件：索引每行按每个文件1 KiB放大（文件名最长128个字符，
            # 加大小、身份与摘要也不到1 KiB），不少于默认的64 KiB（EXPORT-SPLIT-01）。
            row_bytes=65536
            if direct is not None and self._option is not None and self._option.spec.split:
                row_bytes=max(row_bytes,1024*(len(direct.files)+16))
            try:
                self._exports=ArtifactExportStore(budget,path,plan.dataset.session_id,plan.metadata.get('device_label','pending'),
                    integrity=plan.diagnostics.integrity,row_bytes=row_bytes)
            except BaseException as error:
                self._exports=getattr(error,'artifact_export_store_cleanup_owner',None);raise
            for name,option in signal_outputs(plan.outputs):
                try:
                    self.signals.append(RecordSignalExport(plan,budget,cursors,self._exports,path,name,option))
                except BaseException as error:
                    owner=getattr(error,'record_signal_export_cleanup_owner',None)
                    if owner is not None:self.signals.append(owner)
                    raise
        except BaseException as error:
            _cleanup_owner(self,error,'record_exports_cleanup_owner','record stream raw frame export');raise

    def _require_clock(self):
        """多来源片段须有可比时钟；单来源不强求映射。参数: 无。返回: None。异常: 缺同步依据。"""
        plan=self._plan
        options=[]
        if self._option is not None:
            options.append((self._option,{self._option.source}))
        for _,option in signal_outputs(plan.outputs):
            options.append((option,{plan.bindings.resolve(n).source for n in option.spec.signals}))
        for option,sources in options:
            if option.scope!='segments':continue
            for window in (w for w in plan.windows if option.window is None or w.window_id==option.window):
                checked_sources=set(sources)
                rule=next(r for r in plan.rules if r.rule_id==window.event)
                names=set(rule.dependencies)
                choice=dict(plan.intervals.resolved)[window.window_id]
                if choice.driver:names.add(choice.driver)
                checked_sources.update(plan.bindings.resolve(n).source for n in names)
                if not names:checked_sources.update(s.name for s in plan.sources)
                evidenced={item.source for item in plan.bindings.synchronization}
                keys=set()
                for source in plan.bindings.sources:
                    if source.name not in checked_sources:continue
                    clock=source.timebase
                    if source.name in evidenced or clock==plan.dataset.timebase or clock.time_type.value=='absolute' and plan.dataset.timebase.time_type.value=='absolute':
                        keys.add(('dataset',))
                    else:
                        keys.add(('utc',) if clock.time_type.value=='absolute' else ('relative',clock.timebase_id,clock.origin))
                if len(keys)>1:raise ValueError('The export and the windows have no common time base')

    def event(self, event: 'Event') -> None:
        """记下改写的when用到的规则的一次活动（CAN-TOOLS-03/C2）。

        参数: event (Event): 分析得到的一次活动（核心事件）。返回: None。异常: 无。
        起止与计算项scope: {rule: 名}相同：起点随规则的selection_origin（onset取开始、confirmed取确认），终点取结束；
        没有结束时刻或终点不晚于起点的是时刻型事件，只改恰在那一刻的帧，记为(时刻, 时刻+1纳秒)。
        """
        rule_id=event.rule.rule_id
        if rule_id not in self._activities:
            return
        rule=next(item for item in self._plan.rules if item.rule_id==rule_id)
        start=event.confirmed_ns if rule.selection_origin=='confirmed' else event.start_ns
        end=start if event.end_ns is None else event.end_ns
        if end<=start:
            self._moments[rule_id]+=1
            end=start+1
        self._activities[rule_id].append((start,end))

    def _edits(self):
        """写出用的改写集合（第一次用到时建立；之后各份导出共用，计数累加）。

        参数: 无。返回: FrameEditSet；没有改写时为None。异常: 无。
        时间范围: 不写when的改写不限；when指规则的取它的全部活动，指窗口的取它的全部片段；一次也没有时一帧也不改。
        """
        option=self._option
        if option is None or not option.edits:
            return None
        if self._edit_set is None:
            from ..results.frame_edit import NEVER, FrameEditSet
            intervals=[]
            for item in option.edits:
                if item.when is None:
                    intervals.append(())
                    continue
                kind,name=item.when
                found=self._activities[name] if kind=='rule' else self._segments[name]
                intervals.append(tuple(sorted(found)) or NEVER)
            # 打开校正时（C3）连同各报文的计数器、校验码一起交给写出；FrameEditSet各用一份计数从0起的ProtectionSet。
            self._edit_set=FrameEditSet(option.edits,tuple(intervals),protection=option.protection,values=self.edit_values)
        return self._edit_set

    def protection_records(self) -> tuple:
        """打开校正时各报文的计数器、校验码计数与原文件核对结果（运行清单与摘要用，CAN-TOOLS-03/C3）。

        参数: 无。返回: 每个报文一个dict（见results.frame_protection.ProtectionSet.records）的tuple；没打开校正或还没写出时为空tuple。异常: 无。
        """
        if self._edit_set is None or self._edit_set.protection is None:
            return ()
        return tuple(self._edit_set.protection.records())

    def edit_records(self) -> tuple:
        """各条改写的计数（运行清单与摘要用，CAN-TOOLS-03/C2）。

        参数: 无。返回: 每条改写一个dict（edit、where、text、when、frames，及可选table、note）的tuple；没有改写或还没写出时为空tuple。异常: 无。
        值取自取值文件的改写有table：{'where': 配置位置, 'files': [{'name', 'rows'}, ...]}，与转换记录的edit_tables同样的写法。
        时刻型事件只改恰在那一刻的帧：when指的规则全是时刻型事件、一帧也没改到时，note里提醒用窗口。
        """
        if self._edit_set is None:
            return ()
        result=[]
        for item,record in zip(self._option.edits,self._edit_set.records()):
            record=dict(record,when=None if item.when is None else {item.when[0]:item.when[1]})
            if item.table is not None:
                record['table']={'where':item.table.where,'files':[{'name':name,'rows':rows} for name,rows in item.table.files]}
            if item.when is not None and item.when[0]=='rule':
                name=item.when[1]
                found=self._activities[name]
                if found and self._moments[name]==len(found) and record['frames']['hit']==0:
                    record['note']=(f'the activities of rule {name} are moments, so only frames at exactly those moments are edited, '
                                    'and there were none; to edit frames around a moment, use a window with pre and post and when: {window: name}')
            result.append(record)
        return tuple(result)

    def _export(self,actual,segment_id=None,include_end: bool = False,*,cursor=None,index=None,name: 'str | None' = None):
        """借同次封口原帧写一份所需输出。参数: 实际范围/父片段；include_end为是否包含范围终点的原帧；
        cursor为保留了原帧的来源游标，省略时取本次分析的来源游标；index为已预留的导出序号，省略时取下一个序号；
        name (str | None)为这份导出的文件名（已填好{window}与{n}），None时用写出规格里的名字。
        返回: None。异常: 原消费/发布错。"""
        option=self._option
        if cursor is None:
            cursor=next(c for c in self._cursors if c.source_name==option.source)
        store=cursor._raw_store
        if store is None or store.closed or store.state!='sealed':
            raise ValueError('The raw frame export has no sealed input from the same read')
        domain=self._plan.dataset.domain or Interval(0,0)
        interval=actual or Interval(domain.start_ns,domain.start_ns)
        destination=self._exports.next_path() if index is None else self._exports.path/f'export-{index:08d}'
        try:
            if option.resampling is None:
                self._reader=store.iter_frames()
            else:
                context=cursor._dbc_context
                if context is None:raise ValueError('Frame resampling has no encoding definition from the same read')
                if cursor.legacy_frame_storage:
                    source=next(s for s in self._plan.sources if s.name==option.source)
                    try:
                        self._reader=LegacyFrameSamples(store,cursor._message_store,context,self._budget,
                            read_identity=cursor._read_identity,session_id=self._plan.dataset.session_id,channel=source.config.channel,trace=False)
                    except BaseException as error:
                        self._reader=getattr(error,'legacy_frame_samples_cleanup_owner',None);raise
                else:
                    self._reader=store.iter_samples()
                try:
                    self._rebuild=FrameRebuildRead(self._reader,option.resampling,interval,context.pairs(),self._budget,
                        self._exports.path/f'rebuild-{self._exports.count:08d}',backend=self._plan.execution.backend,
                        periods=context.periods,integrity=self._plan.diagnostics.integrity,trace=False,include_end=include_end)
                except BaseException as error:
                    self._rebuild=getattr(error,'frame_rebuild_cleanup_owner',None);raise
                self._reader=None
            files=[]
            # 逐帧导出只合成一个文件：用户给的名字（已填窗口名与片段号）加扩展名（FRAME-CONVERT-01）。
            from ..results.frame_names import fill_name,name_template
            file_name=fill_name(name_template(name if name is not None else option.spec.name,option.spec.format),option.spec.format)
            export_can_frames(self._rebuild or self._reader,option.spec,interval,destination,self._budget,
                source=option.source,device_label=self._plan.metadata.get('device_label','pending'),compact=True,
                integrity=self._plan.diagnostics.integrity,file_consumer=files.extend,include_end=include_end,file_name=file_name,
                edits=self._edits())
            if self._rebuild is not None:self._rebuild.close();self._rebuild=None
            if self._reader is not None:self._reader.close();self._reader=None
            # 帧文件名由用户给，可以不是ASCII（FRAME-CONVERT-01）。
            self._exports.append('can_frames',option.scope,actual,segment_id=segment_id,completed_files=files,index=index,
                ascii_names=False)
        except BaseException as error:
            self._export_owner=getattr(error,'export_cleanup_owner',None)
            self._failed=True;error.record_exports_cleanup_owner=self;raise

    def _defer(self,actual,segment_id,name: 'str | None' = None):
        """直接导出：记下一份导出的范围并预留它的序号，留到seal()一趟写出。

        参数: actual为片段的实际范围，整会话导出为None（范围读完才确定）；segment_id为父片段，整会话为None；
            name (str | None)为这份导出的文件名（已填好{window}与{n}），None时用写出规格里的名字。
        返回: None。异常: 预算错误或导出索引已不能新增。
        """
        try:
            _reserve_owned_ram(self,_PENDING_COST,'_pending_cost')
            index,path=self._exports.reserve()
            self._pending.append((index,path,actual,segment_id,name))
        except BaseException as error:
            self._failed=True;error.record_exports_cleanup_owner=self;raise

    def _write_pending(self):
        """直接导出：把记下的全部范围一趟写出并按预留的序号登记；遇到直接导出不处理的内容时退回原有导出。

        参数: 无。返回: None。异常: 读写、时间规则、预算错误原样传播；失败时直接导出已删除它写出的目录。
        """
        option,plan,pending=self._option,self._plan,self._pending
        try:
            # 未限定分析范围时domain只在来源没有任何帧（整会话）或片段与观测没有交集（片段的实际范围为None）时用到：
            # 范围取分析范围起点处的空区间，与原有导出的_export相同。
            domain=plan.dataset.domain or Interval(0,0)
            if option.scope=='session':
                ranges=[DirectRange.whole_session(domain,plan.dataset.domain_explicit,path,name=name) for _,path,_,_,name in pending]
            else:
                ranges=[DirectRange.window(actual or Interval(domain.start_ns,domain.start_ns),path,name=name)
                        for _,path,actual,_,name in pending]
            resampling=None
            if option.resampling is not None:
                from ..sources.can_spec import LegacyCANSpec
                config=next(source.config for source in plan.sources if source.name==option.source)
                # 解码长度政策决定逐帧路径读取时怎样核对被点名报文的帧长；逐帧路径的分析读取是否分文件进行
                # （与来源游标的判断相同）决定这种错误怎样包装。直接导出照同样的口径报同样的错（FIX-EXPORT-03）。
                wrapped=min(plan.execution.process_count,len(self._direct.files))>1 or self._direct.file_merge=='time_order'
                resampling=DirectResampling(option.resampling,self._context,config.channel,plan.execution.backend,
                    legacy=isinstance(config,LegacyCANSpec),decode_policy=config.decode_policy,wrap_read_errors=wrapped)
            try:
                results,_=export_frames_directly(self._direct.files,self._direct.file_merge,option.spec,ranges,self._budget,
                    source=option.source,device_label=plan.metadata.get('device_label','pending'),resampling=resampling,
                    processes=plan.execution.process_count,integrity=plan.diagnostics.integrity,edits=self._edits())
            except DirectExportUnsupported as error:
                # 写成csv、mf4没有逐帧路径可退：把直接导出不处理的原因告诉用户。
                if option.spec.format in ('csv','mf4'):
                    raise ValueError('Exporting as '+option.spec.format+' failed: the source content is not supported by direct export ('+str(error)+'); export asc or blf instead') from error
                # 分开写出也没有逐帧路径可退（EXPORT-SPLIT-01，用户选定报错而不是悄悄合成一个文件）。
                if option.spec.split:
                    raise ValueError('Writing one file per source file failed: the source content is not supported by direct export ('+str(error)+'); remove split or set it to false to export the source files into one file') from error
                results=None
            if results is None:
                # 退回原有导出：直接导出那一趟的改写计数作废，重新计。
                if self._edit_set is not None:
                    self._edit_set=None
                self._fall_back()
            else:
                # 帧文件名由用户给，可以不是ASCII；分开写出的目录里是源文件数个输出文件加清单（FRAME-CONVERT-01）。
                limits={'max_files':len(self._direct.files)+1} if option.spec.split else {}
                for (index,_,actual,segment_id,_),result in zip(pending,results):
                    # 片段导出登记片段的实际范围（与观测没有交集时为None，与原有导出相同）；整会话导出登记读完后确定的范围。
                    self._exports.append('can_frames',option.scope,result.actual if option.scope=='session' else actual,
                        segment_id=segment_id,completed_files=result.files,index=index,ascii_names=False,**limits)
            self._pending=[]
            _release_owned_ram(self,self._pending_cost,'_pending_cost')
        except BaseException as error:
            self._failed=True;error.record_exports_cleanup_owner=self;raise

    def _fall_back(self):
        """直接导出不处理这批内容：另建保留原帧的来源游标把来源重读一遍，再逐份走原有导出。

        参数: 无。返回: None。异常: 原读取、导出错误；游标留在_fallback，由close()关闭。
        重读只为取得原帧：不解码信号，不影响已经完成的分析结果。
        """
        try:
            self._fallback=self._direct.fallback()
        except BaseException as error:
            self._fallback=getattr(error,'record_source_cleanup_owner',None);raise
        cursor=self._fallback
        while cursor.peek() is not None:
            cursor.advance()
        self.worker_process_count=cursor.worker_process_count
        for index,_,actual,segment_id,name in self._pending:
            include_end=False
            if self._option.scope=='session':
                actual,include_end=self._session_range(cursor)
            self._export(actual,segment_id,include_end,cursor=cursor,index=index,name=name)

    def _session_range(self,cursor):
        """退回原有导出时确定整会话导出的实际范围。参数: cursor为读完的来源游标。返回: (实际范围或None, 是否包含终点)。异常: 无。

        与session()的规则相同。未限定分析范围时，原有路径的分析范围是各来源观测首末的并集，必然包住本来源的首末，
        实际范围就是本来源的首末；这里的计划可能没有把本来源计入（分析读取不再为导出观测它），所以直接取首末。
        """
        if cursor.observed_start is None or cursor.observed_end is None:
            return None,False
        plan=self._plan
        if not plan.dataset.domain_explicit:
            return Interval(cursor.observed_start,cursor.observed_end),True
        domain=plan.dataset.domain
        start,end=max(domain.start_ns,cursor.observed_start),min(domain.end_ns,cursor.observed_end)
        if start>end:
            return None,False
        return Interval(start,end),cursor.observed_end<domain.end_ns

    def session(self):
        """EOF后裁实际会话范围，空输入保持空输出。参数: 无。返回: None。异常: 原导出错。"""
        for signal in self.signals:signal.finish()
        if self._option is None or self._option.scope!='session': return
        if self._direct is not None:
            self._defer(None,None);return
        cursor=next(c for c in self._cursors if c.source_name==self._option.source)
        actual=None;include_end=False
        if cursor.observed_start is not None and cursor.observed_end is not None:
            domain=self._plan.dataset.domain
            start,end=max(domain.start_ns,cursor.observed_start),min(domain.end_ns,cursor.observed_end)
            if start<=end: actual=Interval(start,end)
            # 整会话原帧导出到最后观测时刻为止都要写出：省略domain或显式终点晚于最后观测时包含该时刻；
            # 显式终点不晚于它时仍按含起点不含终点。
            include_end=actual is not None and (not self._plan.dataset.domain_explicit or cursor.observed_end<domain.end_ns)
        if self._option.edits:
            # 有改写时留到seal()：那时规则的全部活动与窗口的全部片段都已知道。
            self._deferred.append((actual,None,include_end,None))
            return
        self._export(actual,include_end=include_end)

    def segment(self,segment):
        """直接接最终片段，不保存第二份片段历史。参数: CompactSegment。返回: None。异常: 原导出错。"""
        for signal in self.signals:signal.segment(segment)
        # 改写的when指这个窗口时记下片段的实际范围（CAN-TOOLS-03/C2）；与观测没有交集的片段没有范围，不记。
        if segment.window_id in self._segments and segment.actual is not None:
            self._segments[segment.window_id].append((segment.actual.start_ns,segment.actual.end_ns))
        if self._option is not None and self._option.scope=='segments' and (self._option.window is None or segment.window_id==self._option.window):
            # 文件名里的{window}换成窗口名，{n}换成这个窗口的第几个片段（从1起，按片段交来的先后）；{source}留给直接导出（FRAME-CONVERT-01）。
            count=self._window_counts.get(segment.window_id,0)+1
            self._window_counts[segment.window_id]=count
            name=self._option.spec.name.replace('{window}',segment.window_id).replace('{n}',str(count))
            if self._direct is not None:
                self._defer(segment.actual,segment.segment_id,name)
            elif self._option.edits:
                self._deferred.append((segment.actual,segment.segment_id,False,name))
            else:
                self._export(segment.actual,segment.segment_id,name=name)

    def seal(self):
        """全部请求完成后封索引；直接导出在这里一趟写出记下的全部范围。参数: 无。返回: None。异常: 原导出/封口错。"""
        if self._pending:
            self._write_pending()
        # 原有导出有改写时留下的各份导出：全部活动与片段都已知道，按交来的先后写出。
        for actual,segment_id,include_end,name in self._deferred:
            self._export(actual,segment_id,include_end,name=name)
        self._deferred=[]
        self._exports.seal();self._finished=True

    def take_exports(self,receiver):
        """唯一移交已完成结果；失败前责任仍可达。参数: 同预算父owner。返回: None。异常: 状态错。"""
        if not self._finished or self._closed or receiver._budget is not self._budget or receiver._artifact_exports is not None:
            raise ResultClosedError('The raw frame output cannot be handed over yet')
        owner=self._exports
        try:
            receiver._artifact_exports=owner
        finally:
            if receiver._artifact_exports is owner: self._exports=None

    @property
    def closed(self):
        """返回实际关闭状态。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """先关当前输出及索引，再释放自有状态；不关闭借用原帧。参数: 无。返回: None。异常: 原关闭错。"""
        if self._closed:return
        while self.signals:
            self.signals[-1].close()
            self.signals.pop()
        for slot in ('_export_owner','_rebuild','_reader','_fallback','_context','_exports'):
            owner=getattr(self,slot)
            if owner is not None: owner.close();setattr(self,slot,None)
        self._plan=self._cursors=self._option=self._direct=self._edit_set=None
        self.edit_values={}
        self._pending=[]
        _release_owned_ram(self,self._pending_cost,'_pending_cost')
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost');self._closed=True
