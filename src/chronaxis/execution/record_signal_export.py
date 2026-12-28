"""会话的信号导出（signal_csv、signal_mf4）随同次合并流在线写出；只暂留最后一个所需时刻组。

最后组在真实EOF范围确定后才写，不保存整段信号历史：整会话导出止于最后一条记录时最后组也写出（SIGNAL-END-01），
其中要重采样的更新不写出、作最后一段的右端点（BUG-RESAMPLE-004）；写明的范围终点不晚于最后一条记录时不含终点，最后组不写。
线性网格仍使用原SignalGrid；未请求的别名不进入本owner。
"""
from dataclasses import replace
from ..core.models import Interval
from ..sources.can_spec import can_field_from_key
from ..legacy.records import field_to_dict
from ..results.signal_exports import SignalCSVWriter
from .record_export_samples import RecordExportSamples
from ..results.budget import _reserve_owned_ram,_release_owned_ram,_cleanup_owner
from .history import _metadata_bytes


class RecordSignalExport:
    """拥有一个在线writer和待定末组，借用最终导出索引。

    by_columns为True时按列驱动把要导出的更新整列交来（observe_columns），不必逐个做成样本：写MF4且没有重采样时才行。
    """
    def __init__(self,plan,budget,cursors,exports,path,name: str,option: 'SignalCSVOutput'):
        """预约必要别名状态；写MF4时读各输入文件的开头取日期。

        参数: 计划/预算/游标/结果索引/历史目录；name (str): signal_csv或signal_mf4；option (SignalCSVOutput): 这份导出的声明。
        返回: owner。异常: 构造原错；写MF4时另有读取输入文件开头的错误。"""
        self._plan,self._budget,self._cursors,self._exports=plan,budget,cursors,exports
        self._held_cost=self._fixed_cost=self._pending_cost=0
        self._writer=self._history=None;self._pending=();self._pending_columns=()
        self._closed=False
        self._name,self._option=name,option
        self._index=None  # 正在写的这份占用的导出序号：两种信号导出同时写，各占各的目录。
        self.by_columns=name=='signal_mf4' and option.spec.resampling is None and option.scope=='session'
        self._definitions=tuple(s.definition for s in plan.signals if s.definition.name in self._option.spec.signals)
        self._names=set(self._option.spec.signals)
        self._sources={d.source for d in self._definitions}
        self._format={}
        if name=='signal_mf4':
            from ..results.signal_mf4 import signal_clock
            self._format={'clock':signal_clock(plan,tuple(self._sources))}
        try:
            _reserve_owned_ram(self,65536+32*_metadata_bytes(self._definitions),'_fixed_cost')
            plan.bindings.require_synchronized(tuple(self._names))
            if self._option.period_driver is not None:
                definition=next(d for d in self._definitions if d.name==self._option.period_driver)
                cursor=next(c for c in cursors if c.source_name==definition.source)
                locator=field_to_dict(can_field_from_key(definition.field))
                period=next(f['cycle_ns'] for f in cursor.metadata['fields'] if f['locator']==locator)
                self._option=replace(self._option,period_driver=None,spec=replace(self._option.spec,
                    resampling=replace(self._option.spec.resampling,period_ns=period)))
            if self._option.scope=='segments':
                try:
                    self._history=RecordExportSamples(budget,path,self._definitions,plan.dataset.session_id)
                except BaseException as error:
                    self._history=getattr(error,'record_export_samples_cleanup_owner',None);raise
        except BaseException as error:
            _cleanup_owner(self,error,'record_signal_export_cleanup_owner','live signal export');raise

    def update_observation(self, plan):
        """接收同次读取已见范围，在线writer不会预造末端样本。参数: 内部计划。返回: None。异常: 无。"""
        self._plan=plan
        if self._writer is not None:
            self._writer.interval=Interval(self._writer.interval.start_ns,plan.dataset.domain.end_ns)
            if self._writer.worker is not None:
                self._writer.worker.interval=self._writer.interval

    def _bounds(self):
        """只查所选来源实际首末，不扫描输入。参数: 无。返回: 实际范围或None。异常: 无。"""
        starts=[c.observed_start for c in self._cursors if c.source_name in self._sources and c.observed_start is not None]
        ends=[c.observed_end for c in self._cursors if c.source_name in self._sources and c.observed_end is not None]
        if not starts or not ends:return None
        domain=self._plan.dataset.domain
        start,end=max(min(starts),domain.start_ns),min(max(ends),domain.end_ns)
        return Interval(start,end) if start<=end else None

    def _begin(self,final=False):
        """第一次需要写出时确定真实起点，末端暂以请求上限约束。参数: 是否EOF。返回: None。异常: 构造原错。"""
        if self._writer is not None:return
        actual=self._bounds();domain=self._plan.dataset.domain
        interval=(actual or Interval(domain.start_ns,domain.start_ns)) if final else Interval(
            domain.start_ns if actual is None else actual.start_ns,domain.end_ns)
        self._make(interval)

    def _make(self,interval: 'Interval'):
        """建立这种格式的写出器。参数: interval为导出范围。返回: None。异常: 构造原错。"""
        writer,options=SignalCSVWriter,{'compact':True}
        if self._name=='signal_mf4':
            from ..results.signal_mf4 import SignalMF4Writer
            writer,options=SignalMF4Writer,self._format
        self._index,path=self._exports.reserve()
        try:
            self._writer=writer(self._option.spec,interval,path,self._budget,
                device_label=self._plan.metadata.get('device_label','pending'),definitions=self._definitions,
                backend=self._plan.execution.backend,integrity=self._plan.diagnostics.integrity,**options)
        except BaseException as error:
            self._writer=getattr(error,'export_cleanup_owner',None);raise

    def _flush(self):
        """交出上一实际组并释放待定费用。参数: 无。返回: None。异常: 原写入/清理错。"""
        for sample in self._pending:self._writer.push(sample)
        self._pending=()
        _release_owned_ram(self,self._pending_cost,'_pending_cost')

    def observe(self,group):
        """仅保所选样本的一个完整时刻；不在最新值状态里重复保存导出值。参数: 真实组。返回: None。异常: 原错。"""
        samples=tuple(sample for sample in group.samples if sample.name in self._names)
        if not samples:return
        if self._history is not None:
            for sample in samples:self._history.append(sample)
            return
        self._begin()
        self._flush()
        _reserve_owned_ram(self,4096+sum(4096+_metadata_bytes(s)*16 for s in samples),'_pending_cost')
        self._pending=samples

    def observe_samples(self, samples: list) -> None:
        """按列驱动一次交来若干个要导出的样本，效果与把它们所在的时间组依次交给observe相同（PERF-ROUND3-01/G4）。

        参数: samples (list): 样本，按到达先后排好（时间不降）；只含本导出选中的信号。
        返回: None。异常: 写出器与预算的原错误。
        逐组交付时，最后一个时刻组总是先留着（要等读取结束、范围的末端确定后才知道它写不写），
        前面的组依次写出。这里照同样的办法：时间等于本批最后一个时刻的样本留作待定，其余的先把此前待定的
        写出、再依次写出；本批开头与此前待定的样本同一时刻时，它们属于同一个时刻组，一起留着。
        待定样本的内存按每个8KiB预留（与时间组暂存每个样本的预留相同），不逐个递归估算。
        """
        if not samples:return
        self._begin()
        last=samples[-1].time_ns
        pending=list(self._pending)
        self._pending=()
        _release_owned_ram(self,self._pending_cost,'_pending_cost')
        if pending and pending[0].time_ns!=last:
            for sample in pending:self._writer.push(sample)
            pending=[]
        for index,sample in enumerate(samples):
            if sample.time_ns==last:
                pending.extend(samples[index:])
                break
            self._writer.push(sample)
        _reserve_owned_ram(self,4096+8192*len(pending),'_pending_cost')
        self._pending=tuple(pending)

    def observe_columns(self,columns: list) -> None:
        """按列驱动一次交来若干列要导出的更新（by_columns为True时用），效果与observe_samples相同。

        参数: columns (list): (信号名, 时间, 是否有效, 取值)，都是等长数组，时间不降；取值里enum为标签的序号。同一信号可以出现多次，先后即到达的先后。
        返回: None。异常: 写出器与预算的原错误。
        最后一个时刻的更新先留着：范围的末端要等读取结束才确定。
        """
        if not columns:return
        self._begin()
        last=max(int(times[-1]) for _,times,_,_ in columns)
        pending=[]
        for name,times,valid,values in (*self._pending_columns,*columns):
            cut=int(times.searchsorted(last))
            if cut:self._writer.push_columns(name,times[:cut],valid[:cut],values[:cut])
            if cut<len(times):pending.append((name,times[cut:].copy(),valid[cut:].copy(),values[cut:].copy()))
        self._pending_columns=tuple(pending)
        _release_owned_ram(self,self._pending_cost,'_pending_cost')
        _reserve_owned_ram(self,4096+sum(512+17*len(item[1]) for item in pending),'_pending_cost')

    def finish(self):
        """EOF收紧末端，再交末组和网格，登记唯一输出。参数: 无。返回: None。异常: 原发布错。"""
        if self._option.scope!='session':return
        self._begin(final=True)
        actual=self._bounds()
        end=self._writer.interval.start_ns if actual is None else actual.end_ns
        # 范围止于所选来源的最后一条记录（没有写分析范围，或写的终点晚于它）时，恰在这一刻的更新也写出（SIGNAL-END-01），
        # 要重采样的作最后一段的右端点（BUG-RESAMPLE-004）；写明的终点不晚于最后一条记录时仍按含起点、不含终点，与原帧导出的规则相同。
        include_end=actual is not None and (not self._plan.dataset.domain_explicit or actual.end_ns<self._plan.dataset.domain.end_ns)
        self._writer.observed_end(end,include_end)
        for item in self._pending_columns:self._writer.push_columns(*item)
        self._pending_columns=()
        self._flush()
        self._writer.complete()
        self._exports.append(self._name,'session',actual,completed_files=self._writer.files,index=self._index)
        self._writer=None

    def segment(self,segment):
        """片段确定后只读必要样本，复用同一导出器。参数: CompactSegment。返回: None。异常: 原导出错。"""
        if self._option.scope!='segments' or self._option.window!=segment.window_id:return
        actual=segment.actual
        interval=actual or Interval(self._plan.dataset.domain.start_ns,self._plan.dataset.domain.start_ns)
        # 写出器接管游标，由它的close一并关闭；失败时留在本对象里，close再关一次。
        self._make(interval)
        self._writer.reader=self._history.rows(interval)
        for sample in self._writer.reader:self._writer.push(sample)
        self._writer.complete()
        self._exports.append(self._name,'segments',actual,segment_id=segment.segment_id,completed_files=self._writer.files,index=self._index)
        self._writer=None

    @property
    def closed(self):
        """返回资源关闭状态。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """关闭尚未发布writer及末组，保留原输入和借用索引。参数: 无。返回: None。异常: 原关闭错。"""
        if self._closed:return
        if self._writer is not None:self._writer.close();self._writer=None
        if self._history is not None:self._history.close();self._history=None
        self._pending=self._pending_columns=();self._plan=self._cursors=self._exports=self._definitions=None
        _release_owned_ram(self,self._pending_cost,'_pending_cost')
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost');self._closed=True
