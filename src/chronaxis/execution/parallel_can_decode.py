"""按文件并行解码并恢复一个来源的连续记录流。

concatenate只预读每个工作进程的一块，按文件顺序消费；time_order先把已校验
的有序文件流写入本次受配额约束的暂存，再稳定归并。父层继续使用原同刻组及
状态机。所有工作进程、管道、暂存和费用归本owner，关闭不会删除输入或他人文件。

列块模式（PERF-COL-01，构造时column_blocks=True）：工作进程把同一次读取和解码的结果收成
列块发送，本类用next_columns按块交出，不再逐条还原记录对象。按文件顺序接续时，序号、文件
边界检查和文件事实与逐条模式相同；按时间归并时，各文件的包先留在内存（不超过内存预算的
八分之一），超出部分才写暂存，然后按“时间、文件位置、文件内先后”归并，输出顺序与逐条堆
归并相同。列块不含原始帧，只能用于不导出原始报文、未开启完整性核对的分析。
"""
from dataclasses import replace
import heapq
from hashlib import sha256
import multiprocessing
import os
from pathlib import Path
import struct
from time import perf_counter
from uuid import uuid4

from .._control_wire import ControlChannel
import numpy as np

from .can_block_codec import decode_block, decode_block_prefix, decode_metadata
from .can_columns import decode_chunk, decode_chunk_prefix, merge_time_order
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..sources.models import freeze_metadata
from ..sources.protocol import SourceReadError
from .history import _metadata_bytes
from .parallel_can_worker import BLOCK_RAM, WIRE_LIMIT, worker_main


# 列块模式按时间归并时，各文件的包留在内存的份额：内存预算除以此数；超出部分写暂存。
COLUMN_MEMORY_DIVISOR = 8


def _with_position(record, input_index, sequence):
    """给本入口刚从固定块核验完成的记录重编号，不再解析其不可变字段键。

    参数: record只能来自本次decode_block；input_index和sequence是待写入的新非负编号。
    返回: 新冻结记录；原始帧、字段值、状态和重建事实继续共享已核不可变内容。
    异常: 新编号、类型、状态或字段对结构非法时沿用内部工厂检查。
    仅供本模块已核记录使用；外部记录构造和新块解码仍完整解析规范字段。
    临时键集合至多4096项，按512+192*4096字节小于1MiB；它在已有8MiB
    接收/归并空间中、6MiB模型上界以外的2MiB余量内，用完即释放，不跨记录缓存。
    """
    from ..sources.text_can_decode import DecodedCANRecord
    if type(record) is not DecodedCANRecord:
        raise TypeError('CAN renumbering needs checked decoded records of this run')
    keys = None
    try:
        keys = {pair[0] for pair in record.values}
        return DecodedCANRecord._from_bound_values(record.source, input_index, sequence,
            record.raw, record.values, record.status, record.frame_values, record.frame_layout, keys)
    finally:
        if keys is not None:
            keys.clear()
        keys = None


class ParallelCANDecodeRead:
    """拥有有限文件工作槽及唯一有序输出；文件EOF不结束来源。

    各槽最多一个在途块。父预付子账本上限及接收展开空间，记录的长期消费者
    自行计费；归并时工作进程已退出，再为每个打开的暂存块预付空间。
    """

    def __init__(self,spec,budget,signals,*,process_count,work_dir,emit_frame_ids=None,**options):
        """保存冻结文件任务，不读输入。参数: 来源/共享预算/绑定及执行选项。返回: owner。异常: 类型/预算。
        """
        self.spec,self._budget,self.signals=spec,budget,signals
        self._process_count=min(process_count,len(spec.inputs))
        self._work_dir=Path(work_dir)
        self._options=dict(options,emit_frame_ids=emit_frame_ids)
        self._integrity=options.get('integrity',True)
        # 列块模式随文件任务告知工作进程；列块不带完整性摘要，两者不能同时开启。
        self._columns=bool(options.get('column_blocks',False))
        if self._columns and self._integrity:
            raise ValueError('Column block mode does not support integrity checks')
        self._packets_cost=0
        self._column_packets=[];self._column_handles={};self._merged=None
        context=self._options.pop('database_context',None)
        self._frame_context=None if context is None else (context.rules,context._cycle_periods,context._integrity if hasattr(context,'_integrity') else options.get('integrity',True))
        self._held_cost=self._fixed_cost=self._workers_cost=self._merge_cost=0
        self._metadata_extra_cost=0
        self._metadata_credit=self._metadata_model_cost=self._ready_model_cost=0
        self._slots=[];self._file_slots={};self._facts={}
        self._next_file=self._index=self._offset=self._sequence=0
        self._records=();self._position=0;self._pending_eof=False
        self._last_time=self._last_order=None
        self._metadata=None;self._root=None;self._paths=[];self._handles=[];self._heap=[]
        self._disk_blocks=[];self._disk_eof=[]
        self._closed=self._exhausted=self._started=self._spooled=False
        self.count=self.decode_calls=self.retained_count=0
        self.first_ns=self.last_ns=None
        self.timings=dict(worker_read_seconds=0.,worker_serialize_seconds=0.,worker_wait_seconds=0.,
                          worker_send_seconds=0.,main_wait_seconds=0.,received_bytes=0,worker_pids=[],files={})
        try:
            declarations = _metadata_bytes((tuple(str(item.path) for item in spec.inputs),signals,self._options))
            # 原32D预约不变。其中8D只用于持久READY及其暂存，不再算作其它阶段余量。
            # 余24D+1MiB覆盖原声明D、两份固定控制容器至多2D，以及最坏JSON转义下
            # 当前文本/ASCII片/累计编码三份至多18D；小头、64KiB片和其它槽用固定余量。
            # send返回即释放编码树，READY不与本槽控制编码或前一数据块重叠。
            self._metadata_credit=8*declarations
            _reserve_owned_ram(self,1048576+32*declarations, '_fixed_cost')
        except BaseException as error:
            _cleanup_owner(self,error,'text_can_cleanup_owner','parallel CAN setup')
            raise

    @property
    def closed(self):
        """返回实际关闭事实。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    @property
    def exhausted(self):
        """返回完整来源结束事实。参数: 无。返回: bool。异常: 无。"""
        return self._exhausted

    @property
    def metadata(self):
        """返回同次DBC元数据。参数: 无。返回: 冻结映射。异常: 未开始时拒绝。"""
        if self._metadata is None:
            raise SourceReadError('Parallel CAN has no metadata yet')
        return self._metadata

    def _receive(self,slot):
        """接收独立控制消息并监测退出。参数: 工作槽。返回: tuple。异常: 子错误/崩溃/取消。
        """
        started=perf_counter()
        while slot.get('reply') is None:
            # 每个槽最多保留一个控制通知；后续文件的错误不必等前文件读完才暴露。
            for other in self._slots:
                if other.get('control') is not None and other.get('reply') is None and other['control'].poll():
                    try:
                        message=other['control'].recv()
                    except EOFError as error:
                        raise SourceReadError('The CAN worker process control connection closed early') from error
                    if message[0]=='error':
                        raise SourceReadError(f"{self.spec.inputs[other['file']].path}: {message[1]}: {message[2]}")
                    other['reply']=message
            if slot.get('reply') is not None:
                break
            if slot['process'].exitcode is not None:
                raise SourceReadError(f"A CAN worker process exited unexpectedly: {self.spec.inputs[slot['file']].path}, exit code {slot['process'].exitcode}")
            slot['control'].poll(0.05)
        self.timings['main_wait_seconds']+=perf_counter()-started
        try:
            reply=slot.pop('reply')
        except EOFError as error:
            raise SourceReadError('The CAN worker process control connection closed early') from error
        if reply[0]=='error':
            raise SourceReadError(f"{self.spec.inputs[slot['file']].path}: {reply[1]}: {reply[2]}")
        return reply

    def _bytes(self,slot,size):
        """接收已预付且限定长度的数据。参数: 槽/声明长度。返回: bytes。异常: 断连/协议错。
        """
        if type(size) is not int or not 0<size<=WIRE_LIMIT:
            raise SourceReadError('Invalid stated CAN data block length')
        while not slot['data'].poll(0.05):
            if slot['process'].exitcode is not None:
                raise SourceReadError('The CAN worker process exited during a transfer')
        packet=slot['data'].recv_bytes(WIRE_LIMIT)
        if len(packet)!=size:
            raise SourceReadError('CAN data block length does not match')
        self.timings['received_bytes']+=size
        return packet

    def _assign(self,slot,index):
        """给空闲进程一个冻结文件并核元数据。参数: 槽/文件位置。返回: None。异常: 读取或声明不符。
        """
        slot.update(file=index,block=0)
        spec=replace(self.spec,inputs=(self.spec.inputs[index],),file_merge='concatenate')
        slot['control'].send(('file',spec,self.signals,self._options,self._worker_limit,self._frame_context))
        reply=self._receive(slot)
        if reply[0]!='ready' or reply[1]!=slot['process'].pid:
            raise SourceReadError('The CAN worker process setup identity does not match')
        self._accept_metadata(self._bytes(slot,reply[2]))
        self._file_slots[index]=slot
        # 每槽只许可一个块；许可之前已在父账本支付远端及接收空间。
        slot['control'].send(('next',))

    def _accept_metadata(self,packet):
        """在原费用份额内接收READY，仅为实际超出的固定图预付差额。

        参数: packet为已按512KiB上限接收的当前包。
        返回: None，首份冻结事实保留到close，后续只比较后释放。
        异常: 包错误、事实不同、预算或取消；退款失败附注保原错及可重试拥有者。
        """
        decoded=metadata=None
        self._ready_model_cost=0
        size=len(packet)
        def reserve_model(amount):
            """先给新图及冻结副本付费。参数: amount单图上界。返回: None。异常: 原预算错误。"""
            self._ready_model_cost=amount
            # 首份已保留的图先占8D；超过8D的持久差额另有真实_metadata_extra_cost。
            # 当前槽8MiB只在没有数据块时使用。未知DBC单位由包内文本费用覆盖。
            free_credit=max(0,self._metadata_credit-self._metadata_model_cost)
            persistent=max(0,self._metadata_model_cost-self._metadata_credit)
            required=persistent+max(0,2*amount+size-BLOCK_RAM-free_credit)
            if required>self._metadata_extra_cost:
                _reserve_owned_ram(self,required-self._metadata_extra_cost,'_metadata_extra_cost')
        try:
            decoded=decode_metadata(packet,on_expand=reserve_model)
            metadata=freeze_metadata(decoded)
            if self._metadata is None:
                extra=max(0,self._ready_model_cost-self._metadata_credit)
                if extra>self._metadata_extra_cost:
                    # 同一费用槽从暂存转为持久事实，只补差额，不把同一冻结图付两次。
                    # 数据槽仍持有当前图时完成预约，worker退出后仍有真实登记。
                    _reserve_owned_ram(self,extra-self._metadata_extra_cost,'_metadata_extra_cost')
                self._metadata=metadata
                self._metadata_model_cost=self._ready_model_cost
            elif metadata!=self._metadata:
                raise SourceReadError('Parallel files use different DBC metadata')
        except BaseException as error:
            decoded=metadata=packet=None
            try:
                persistent=max(0,self._metadata_model_cost-self._metadata_credit)
                _release_owned_ram(self,self._metadata_extra_cost-persistent,'_metadata_extra_cost')
            except BaseException as cleanup:
                error.add_note('Releasing the READY temporary budget failed: '+type(cleanup).__name__)
            raise
        else:
            decoded=metadata=packet=None
            persistent=max(0,self._metadata_model_cost-self._metadata_credit)
            _release_owned_ram(self,self._metadata_extra_cost-persistent,'_metadata_extra_cost')
        finally:
            self._ready_model_cost=0

    @property
    def worker_process_count(self):
        """返回本次实际启动的文件工作进程数，关闭后仍可查看。参数: 无。返回: 非负int。异常: 无。"""
        return len(self.timings['worker_pids'])

    def prepare_metadata(self):
        """启动有限工作槽，只初始化DBC再授予首块。参数: 无。返回: 元数据。异常: 启动/预算/元数据错。
        """
        if self._closed:
            raise SourceReadError('Parallel CAN is closed')
        if self._started:
            return self.metadata
        try:
            # DBC估算与现有文本读取器一致，另计绑定图、单块构造及父接收展开。
            # 没有DBC的来源（FRAME-CONVERT-01）不加载DBC，这部分按0计。
            dbc_bytes=0 if self.spec.dbc_path is None else self.spec.dbc_path.stat().st_size
            self._worker_limit=BLOCK_RAM+4*1048576+dbc_bytes*64+64*_metadata_bytes((self.signals,self._options,self._frame_context))
            _reserve_owned_ram(self,self._process_count*(self._worker_limit+BLOCK_RAM),'_workers_cost')
            context=multiprocessing.get_context('spawn')
            for _ in range(self._process_count):
                slot=dict(process=None,control=None,data=None,child_control=None,child_data=None,
                          tree=None,startup=None,file=self._next_file,started=False)
                self._slots.append(slot)
                slot['control'],slot['child_control']=context.Pipe()
                slot['control']=ControlChannel(slot['control'],'can',parent=True,max_bytes=self._worker_limit)
                slot['child_control']=ControlChannel(slot['child_control'],'can',parent=False,max_bytes=self._worker_limit)
                slot['data'],slot['child_data']=context.Pipe(duplex=False)
                from .._process_start import spawn_entry
                try:
                    target,args,slot['startup']=spawn_entry(context,worker_main,(slot['child_control'],slot['child_data']))
                except BaseException as error:
                    slot['startup']=getattr(error,'process_start_cleanup_owner',None)
                    raise
                process=context.Process(target=target,args=args)
                slot['process']=process
                process.start();slot['started']=True
                from ..batch.process_tree import ProcessTree
                try:
                    slot['tree']=(ProcessTree(process.pid) if slot['startup'] is None else
                        ProcessTree(process.pid,registration=slot['startup'],process=process))
                except BaseException as error:
                    slot['tree']=getattr(error,'process_tree_cleanup_owner',None)
                    raise
                if slot['startup'] is not None:
                    slot['startup'].close();slot['startup']=None
                for key in ('child_control','child_data'):
                    connection=slot[key]
                    try:
                        connection.close()
                    finally:
                        if connection.closed:
                            slot[key]=None
                self.timings['worker_pids'].append(process.pid)
                self._assign(slot,self._next_file)
                self._next_file+=1
            self._started=True
            return self.metadata
        except BaseException as error:
            _cleanup_owner(self,error,'text_can_cleanup_owner','parallel CAN start')
            raise

    def _block(self,index,*,records=True):
        """收一块并记录已见事实，原始计数不以传输记录数替代。

        参数: index为文件位置；records为False时只解码包头和文件事实（time_order暂存用，BUG-P5-004），
            记录留到归并读回时由_push完整解码并核身份。
        返回: (记录list或None, eof, facts, 原包bytes)。异常: 协议/读取错误。
        """
        slot=self._file_slots[index]
        reply=self._receive(slot)
        if reply[0]!='block':
            raise SourceReadError('CAN data block control type does not match')
        packet=self._bytes(slot,reply[1])
        sent=self._receive(slot)
        if sent[0]!='sent':
            raise SourceReadError('The CAN data block has no send confirmation')
        if records:
            number,records,eof,facts=decode_block(packet)
            if number!=slot['block'] or type(records) is not list or len(records)>64:
                raise SourceReadError('CAN file data block number or length does not match')
            self._record_identity(index,records)
        else:
            # 暂存路径不在这里展开记录：块号仍须连续，事实仍立即用于观测范围。
            number,eof,facts=(decode_chunk_prefix if self._columns else decode_block_prefix)(packet)
            records=None
            if number!=slot['block']:
                raise SourceReadError('CAN file data block number or length does not match')
        slot['block']+=1
        self.timings['worker_read_seconds']+=reply[2]
        self.timings['worker_serialize_seconds']+=reply[3]
        self.timings['worker_wait_seconds']+=reply[4]
        self.timings['worker_send_seconds']+=sent[1]
        profile=self.timings['files'].setdefault(str(index),dict(pid=slot['process'].pid,read_seconds=0.,
            serialize_seconds=0.,credit_wait_seconds=0.,send_seconds=0.,bytes=0,max_block_bytes=0))
        for name,value in zip(('read_seconds','serialize_seconds','credit_wait_seconds','send_seconds'),(*reply[2:5],sent[1])):
            profile[name]+=value
        profile['bytes']+=len(packet);profile['max_block_bytes']=max(profile['max_block_bytes'],len(packet))
        self._facts[index]=facts
        self.count=sum(f['count'] for f in self._facts.values())
        self.decode_calls=sum(f['decode_calls'] for f in self._facts.values())
        starts=[f['first_ns'] for f in self._facts.values() if f['first_ns'] is not None]
        ends=[f['last_ns'] for f in self._facts.values() if f['last_ns'] is not None]
        self.first_ns=min(starts) if starts else None
        self.last_ns=max(ends) if ends else None
        return records,eof,facts,packet

    def _record_identity(self,index,records):
        """核当前包的来源和文件身份，不将包内路径用作新文件打开目标。

        参数: index为当前输入位置，records为本包已恢复记录。
        返回: None。
        异常: 来源、原文件或序号不同步时SourceReadError。
        """
        expected=self.spec.inputs[index].path
        if any(record.source!=self.spec.name or record.input_index!=0
                or record.raw.path!=expected or record.sequence!=record.raw.sequence for record in records):
            raise SourceReadError('CAN data block source or file identity does not match')

    def _next_task(self,index):
        """完成文件后复用同一工作槽；没有下一文件时保留槽待统一关闭。参数: 文件位置。返回: None。异常: 初始化错。
        """
        slot=self._file_slots.pop(index)
        if self._next_file<len(self.spec.inputs):
            self._assign(slot,self._next_file)
            self._next_file+=1

    def _stop_workers(self,*,completed=False):
        """关闭全部本次进程和管道，不等待满管道自行排空。参数: 无。返回: None。异常: 真实关闭失败保留槽。
        """
        failure=None
        while self._slots:
            slot=self._slots[-1];process=slot['process']
            # 按实际PID识别start已经生效后取消，不能只依赖尚未来得及写入的started标志。
            if process is not None and not getattr(process,'_closed',False) and process.pid is not None:
                if process.is_alive():
                    try:
                        slot['control'].send(('close',))
                    except (OSError,EOFError):
                        pass
                    process.join(2 if completed else 0.15)
                if process.is_alive():
                    process.terminate();process.join(2)
                    if completed:
                        failure=SourceReadError('A CAN worker process did not finish normally')
                if process.is_alive() and slot['tree'] is not None:
                    slot['tree'].close();slot['tree']=None
                if process.is_alive():
                    raise SourceReadError('A CAN worker process has not exited yet')
                if completed and process.exitcode!=0:
                    failure=SourceReadError(f'A CAN worker process exit code is not 0: {process.exitcode}')
            if slot['tree'] is not None:
                slot['tree'].close();slot['tree']=None
            if process is not None:
                if not getattr(process,'_closed',False):
                    process.close()
                slot['process']=None
            for key in ('control','data','child_control','child_data','startup'):
                connection=slot.get(key)
                if connection is not None:
                    try:
                        connection.close()
                    finally:
                        if connection.closed:
                            slot[key]=None
            self._slots.pop()
        self._file_slots.clear()
        _release_owned_ram(self,self._workers_cost,'_workers_cost')
        if failure is not None:
            raise failure

    def _prepare_sorted(self):
        """先流式暂存已校验文件，再释放进程额度开始归并。参数: 无。返回: None。异常: 配额/IO/原输入错误。
        """
        root=self._work_dir/('file-merge-'+uuid4().hex)
        root.mkdir(parents=True,exist_ok=False)
        self._root=root
        writers={}
        try:
            # 轮询已就绪槽，不让慢文件阻止其他文件继续解码和受配额约束地落盘。
            while self._file_slots:
                ready=[index for index,slot in self._file_slots.items() if slot.get('reply') is not None or slot['control'].poll() or slot['process'].exitcode is not None]
                if not ready:
                    index=next(iter(self._file_slots))
                    self._file_slots[index]['control'].poll(0.05)
                    continue
                for index in ready:
                    # 只读包头和事实即写暂存；完整解码只在归并读回时做一次（BUG-P5-004）。
                    records,eof,facts,packet=self._block(index,records=False)
                    if index not in writers:
                        path=self._root/(str(index)+'.blocks')
                        handle=path.open('xb');self._paths.append(path);writers[index]=handle
                    # CND1本身的8字节头提供落盘分帧，不再重复保存一份包长。
                    self._budget.reserve_spool(len(packet)+(32 if self._integrity else 0))
                    writers[index].write(packet[:8])
                    if self._integrity:
                        writers[index].write(sha256(packet).digest())
                    writers[index].write(memoryview(packet)[8:])
                    # 释放接收对象后再许可下一块，禁止两块同时占用同一额度。
                    records=packet=None
                    if eof:
                        writers.pop(index).close();self._next_task(index)
                    else:
                        self._file_slots[index]['control'].send(('next',))
        finally:
            for handle in writers.values():
                handle.close()
        self._stop_workers(completed=True)
        # 每个归并输入最多保留一个有界块；过多文件不足预算时明确失败。
        _reserve_owned_ram(self,len(self.spec.inputs)*BLOCK_RAM,'_merge_cost')
        for index in range(len(self.spec.inputs)):
            handle=(self._root/(str(index)+'.blocks')).open('rb');self._handles.append(handle)
        self._stream_records=[((),0) for _ in self._handles]
        self._disk_blocks=[0 for _ in self._handles]
        self._disk_eof=[False for _ in self._handles]
        for index in range(len(self._handles)):
            self._push(index)
        self._spooled=True

    def _push(self,index):
        """为一个有序文件取下一记录，堆键固定时间/文件位置/局部序号。参数: index。返回: None。异常: 暂存截断。
        """
        records,position=self._stream_records[index]
        while position==len(records):
            header=self._handles[index].read(8)
            if not header:
                if not self._disk_eof[index]:
                    raise SourceReadError('The CAN merge temporary file has no end of file')
                self._stream_records[index]=((),0)
                return
            if self._disk_eof[index]:
                raise SourceReadError('The CAN merge temporary file has data after the end of file')
            if len(header)!=8:
                raise SourceReadError('The CAN merge temporary length header is cut off')
            magic,size=struct.unpack('!4sI',header)
            if magic!=b'CND1' or not 0<size<=WIRE_LIMIT-8:
                raise SourceReadError('Invalid CAN merge temporary block version or length')
            expected=self._handles[index].read(32) if self._integrity else None
            body=self._handles[index].read(size)
            if len(body)!=size:
                raise SourceReadError('A CAN merge temporary block is cut off')
            packet=header+body
            body=None
            if expected is not None and sha256(packet).digest()!=expected:
                raise SourceReadError('The CAN merge temporary file failed its integrity check')
            number,records,eof,_=decode_block(packet)
            # 收包时只核了块号和事实；记录条数和来源身份在这里（唯一一次完整解码）核对。
            if number!=self._disk_blocks[index] or len(records)>64:
                raise SourceReadError('CAN merge temporary block number does not match')
            self._record_identity(index,records)
            self._disk_blocks[index]+=1
            self._disk_eof[index]=eof
            position=0
        record=records[position]
        self._stream_records[index]=(records,position+1)
        heapq.heappush(self._heap,(record.raw.time_ns,index,record.raw.sequence,record))

    def _collect_columns(self):
        """按时间归并前收齐各文件的列块包：先留内存，超出份额后写暂存。

        参数: 无。返回: None；返回时工作进程已正常结束。异常: 读取、预算、配额或IO错误。
        内存份额为内存预算的八分之一；一旦开始写暂存，之后的包都写暂存，保证每个文件内
        “内存中的包在前、暂存中的包在后”，读回时顺序不变。
        """
        count=len(self.spec.inputs)
        share=self._budget.memory_budget_bytes//COLUMN_MEMORY_DIVISOR
        self._column_packets=[[] for _ in range(count)]
        writers={}
        try:
            # 轮询已就绪的槽，慢文件不阻止其他文件继续解码。
            while self._file_slots:
                ready=[index for index,slot in self._file_slots.items() if slot.get('reply') is not None or slot['control'].poll() or slot['process'].exitcode is not None]
                if not ready:
                    index=next(iter(self._file_slots))
                    self._file_slots[index]['control'].poll(0.05)
                    continue
                for index in ready:
                    _,eof,_,packet=self._block(index,records=False)
                    if self._root is None and self._packets_cost+len(packet)<=share:
                        _reserve_owned_ram(self,len(packet),'_packets_cost')
                        self._column_packets[index].append(packet)
                    else:
                        if self._root is None:
                            root=self._work_dir/('file-merge-'+uuid4().hex)
                            root.mkdir(parents=True,exist_ok=False)
                            self._root=root
                        if index not in writers:
                            path=self._root/(str(index)+'.columns')
                            handle=path.open('xb');self._paths.append(path);writers[index]=handle
                        # 暂存分帧：4字节包长加原包；写入前先记磁盘配额。
                        self._budget.reserve_spool(4+len(packet))
                        writers[index].write(struct.pack('!I',len(packet)))
                        writers[index].write(packet)
                    packet=None
                    if eof:
                        if index in writers:
                            writers.pop(index).close()
                        self._next_task(index)
                    else:
                        self._file_slots[index]['control'].send(('next',))
        finally:
            for handle in writers.values():
                handle.close()
        self._stop_workers(completed=True)
        for index in range(count):
            path=self._root/(str(index)+'.columns') if self._root is not None else None
            if path is not None and path in self._paths:
                handle=path.open('rb');self._handles.append(handle);self._column_handles[index]=handle
        # 归并时每个文件通常只有一两块在内存；先按每文件1MiB预约，实际超出时由_hold补足。
        _reserve_owned_ram(self,count*1048576,'_merge_cost')

    def _hold(self,loaded):
        """归并中已取出、尚未交出的行超过已预约空间时补足预约。

        参数: loaded为这些行当前所占字节。返回: None。异常: 预算不足时原预算错误。
        取出的块、切出的前后两段和归并输出会短暂并存，所以按两倍加每文件1MiB计。
        """
        needed=2*loaded+len(self.spec.inputs)*1048576
        if needed>self._merge_cost:
            _reserve_owned_ram(self,needed-self._merge_cost,'_merge_cost')

    def _column_stream(self,index):
        """按文件内顺序交出一个文件已收齐的列块，供归并使用。

        参数: index为文件位置。返回: 生成器，逐个交出CANColumnChunk。
        异常: SourceReadError为块号不连续、暂存截断或缺少文件结束标志；列块身份不符时CANBlockError。
        内存中的包解开后立即退还其预约；暂存中的包按写入顺序读回。
        """
        path=str(self.spec.inputs[index].path)
        number=0
        eof=False
        packets=self._column_packets[index]
        for position in range(len(packets)):
            packet=packets[position];packets[position]=None
            found,chunk,eof,_=decode_chunk(packet,source=self.spec.name,path=path)
            size=len(packet);packet=None
            _release_owned_ram(self,size,'_packets_cost')
            if found!=number:
                raise SourceReadError('CAN merge temporary block number does not match')
            number+=1
            yield chunk
        handle=self._column_handles.get(index)
        while handle is not None:
            header=handle.read(4)
            if not header:
                break
            if eof:
                raise SourceReadError('The CAN merge temporary file has data after the end of file')
            if len(header)!=4:
                raise SourceReadError('The CAN merge temporary length header is cut off')
            size=struct.unpack('!I',header)[0]
            if not 0<size<=WIRE_LIMIT:
                raise SourceReadError('Invalid CAN merge temporary block version or length')
            packet=handle.read(size)
            if len(packet)!=size:
                raise SourceReadError('A CAN merge temporary block is cut off')
            found,chunk,eof,_=decode_chunk(packet,source=self.spec.name,path=path)
            packet=None
            if found!=number:
                raise SourceReadError('CAN merge temporary block number does not match')
            number+=1
            yield chunk
        if not eof:
            raise SourceReadError('The CAN merge temporary file has no end of file')

    def next_columns(self):
        """列块模式下返回按归并政策排好的下一个列块。

        参数: 无。返回: CANColumnChunk（至少一行），序号列已是来源内的最终序号；来源结束返回None。
        异常: 读取、预算、文件边界回退（文字与逐条模式相同）或“CAN归并输出时间回退”。
        按文件顺序接续：序号＝此前各文件的报文总数＋文件内序号，与逐条模式相同。
        按时间归并：序号为输出计数，与逐条模式相同。
        """
        if not self._columns:
            raise SourceReadError('Parallel CAN column block mode is not on')
        if self._closed or self._exhausted:
            return None
        try:
            self.prepare_metadata()
            if self.spec.file_merge=='time_order':
                if self._merged is None:
                    self._collect_columns()
                    self._merged=merge_time_order([self._column_stream(index) for index in range(len(self.spec.inputs))],self._hold)
                chunk=next(self._merged,None)
                if chunk is None:
                    self._exhausted=True
                    return None
                chunk.sequences=np.arange(self._sequence,self._sequence+len(chunk),dtype=np.int64)
                self._sequence+=len(chunk)
            else:
                while True:
                    if self._pending_eof:
                        # 与逐条模式相同：文件读完时再核一次边界，累计序号偏移并把工作槽交给下一个文件。
                        fact=self._facts[self._index]
                        if fact['first_order_time'] is not None and self._last_order is not None and fact['first_order_time']<self._last_order:
                            raise SourceReadError(self._boundary(fact))
                        self._last_order=fact['last_order_time'] if fact['last_order_time'] is not None else self._last_order
                        self._offset+=fact['count'];self._next_task(self._index);self._index+=1
                        self._pending_eof=False
                    if self._index==len(self.spec.inputs):
                        self._stop_workers(completed=True);self._exhausted=True
                        return None
                    _,eof,fact,packet=self._block(self._index,records=False)
                    if fact['first_order_time'] is not None and self._last_order is not None and fact['first_order_time']<self._last_order:
                        raise SourceReadError(self._boundary(fact))
                    _,chunk,_,_=decode_chunk(packet,source=self.spec.name,path=str(self.spec.inputs[self._index].path))
                    self._pending_eof=eof
                    # 当前包已解开；子进程可以开始构造下一块。
                    packet=None
                    if not eof:
                        self._file_slots[self._index]['control'].send(('next',))
                    if len(chunk):
                        chunk.sequences=chunk.sequences+self._offset
                        break
            self._check_column_times(chunk)
            self.retained_count+=len(chunk)
            return chunk
        except BaseException as error:
            _cleanup_owner(self,error,'text_can_cleanup_owner','parallel CAN reading')
            raise

    def _check_column_times(self,chunk):
        """核对输出时间不回退，规则与逐条模式逐条比较相同。

        参数: chunk为即将交出的列块。返回: None。异常: SourceReadError('CAN归并输出时间回退')。
        没有时间的行不参与比较，并使下一行不与更早的行比较（逐条模式的原有行为）。
        """
        times=chunk.times
        if chunk.missing is None:
            if (self._last_time is not None and int(times[0])<self._last_time) or bool(np.any(times[1:]<times[:-1])):
                raise SourceReadError('Time goes backwards in the merged CAN output')
            self._last_time=int(times[-1])
            return
        for value,absent in zip(times.tolist(),chunk.missing.tolist()):
            current=None if absent else value
            if current is not None and self._last_time is not None and current<self._last_time:
                raise SourceReadError('Time goes backwards in the merged CAN output')
            self._last_time=current

    def __iter__(self):
        """返回本次游标。参数: 无。返回: self。异常: 无。"""
        return self

    def _boundary(self, fact: dict) -> str:
        """说明文件边界回退及按日期的处理办法。参数: fact为当前文件的已接收事实。返回: str。异常: 无。

        首个日期参照取已接收文件中最靠前且有日期的一份；只组织文字，不改变报错或时间。
        """
        from ..sources.asc import ASCSpec
        from ..sources.file_boundaries import boundary_message
        item=self.spec.inputs[self._index]
        first=next((self._facts[i]['anchor_ns'] for i in sorted(self._facts) if self._facts[i]['anchor_ns'] is not None),None)
        # 已有逐文件偏移（手写或运行开始自动补的，FIX-RIGID-01/B2）时不再建议按日期写offset，只说明整秒日期或顺序问题。
        return boundary_message(self._last_order,fact['first_order_time'],
            relative=type(item) is ASCSpec and item.time_reference=='relative' and not item.file_offset_ns,name=item.path.name,
            current_anchor=fact['anchor_ns'],first_anchor=first,current_fraction=fact['anchor_fraction'])

    def __next__(self):
        """返回按明确归并政策排序的下一记录。参数: 无。返回: DecodedCANRecord。异常: EOF或读取/预算错。
        """
        if self._columns:
            raise SourceReadError('Column block mode must be read with next_columns')
        if self._closed or self._exhausted:
            raise StopIteration
        try:
            self.prepare_metadata()
            if self.spec.file_merge=='time_order':
                if not self._spooled:
                    self._prepare_sorted()
                if not self._heap:
                    self._exhausted=True
                    raise StopIteration
                _,index,_,record=heapq.heappop(self._heap)
                result=_with_position(record,index,self._sequence)
                self._sequence+=1
                self._push(index)
            else:
                while self._position==len(self._records):
                    self._records=()
                    if self._pending_eof:
                        fact=self._facts[self._index]
                        if fact['first_order_time'] is not None and self._last_order is not None and fact['first_order_time']<self._last_order:
                            raise SourceReadError(self._boundary(fact))
                        self._last_order=fact['last_order_time'] if fact['last_order_time'] is not None else self._last_order
                        self._offset+=fact['count'];self._next_task(self._index);self._index+=1
                        self._pending_eof=False
                    if self._index==len(self.spec.inputs):
                        self._stop_workers(completed=True);self._exhausted=True
                        raise StopIteration
                    records,eof,fact,packet=self._block(self._index)
                    if fact['first_order_time'] is not None and self._last_order is not None and fact['first_order_time']<self._last_order:
                        raise SourceReadError(self._boundary(fact))
                    self._records=records;self._position=0;self._pending_eof=eof
                    # 当前块已由父接收额度承担，子侧原额度可构造下一块；二者费用分别预付。
                    packet=None
                    if not eof:
                        self._file_slots[self._index]['control'].send(('next',))
                record=self._records[self._position];self._position+=1
                result=_with_position(record,self._index,self._offset+record.raw.sequence)
            if result.raw.time_ns is not None and self._last_time is not None and result.raw.time_ns<self._last_time:
                raise SourceReadError('Time goes backwards in the merged CAN output')
            self._last_time=result.raw.time_ns;self.retained_count+=1
            return result
        except StopIteration:
            raise
        except BaseException as error:
            _cleanup_owner(self,error,'text_can_cleanup_owner','parallel CAN reading')
            raise

    def close(self):
        """释放本次进程、块和登记暂存。参数: 无。返回: None。异常: 清理失败可重试。
        """
        if self._closed:
            return
        self._records=();self._heap.clear()
        if hasattr(self,'_stream_records'):
            self._stream_records.clear()
        # 列块模式：先停归并生成器，再丢弃仍在内存的包并退还其预约；暂存文件由下面的统一清理删除。
        if self._merged is not None:
            self._merged.close();self._merged=None
        self._column_packets=[];self._column_handles={}
        _release_owned_ram(self,self._packets_cost,'_packets_cost')
        self._stop_workers()
        while self._handles:
            _close_file_handle(self._handles[-1]);self._handles.pop()
        while self._paths:
            self._paths[-1].unlink(missing_ok=True);self._paths.pop()
        if self._root is not None:
            self._root.rmdir();self._root=None
        self._metadata=None;self._metadata_model_cost=0
        _release_owned_ram(self,self._metadata_extra_cost,'_metadata_extra_cost')
        _release_owned_ram(self,self._merge_cost,'_merge_cost')
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost')
        self._closed=True
