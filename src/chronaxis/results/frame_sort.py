"""为离线报文导出进行有界磁盘排序，不把整段报文留在内存。

输入为有限标量排序键和新导出自己的JSON记录，输出按键稳定排列的记录流。
写入（FIX-EXPORT-02）：缓冲最多64行，排好后只要最小的一行不早于当前文件的最后一行，就接着写进同一个文件，否则另起一个文件。
    读到的原帧、按时间算出的输出本来就基本按顺序到达，因此通常只写成一个或几个文件，不再每64行一个小文件。
封口：文件多于16个时才两两归并（每次只开两路输入，旧文件留作诊断且累计计入spool），降到16个以内为止。
回读：把剩下的文件按（键、追加先后）合并着读，不再重写一遍；等键仍按追加先后，结果与全部归并成一个文件相同。
旧调用默认用摘要绑定每行与结束标记；新版仅显式完整性诊断时启用。
不启用摘要时仍校验行结构、行长和结束计数，拒绝截断，不提供防篡改证明。
所有句柄在owner上登记，持续关闭失败仍可重试；本模块不读原日志或加载DBC。
"""

from hashlib import blake2b
from heapq import merge
from hmac import compare_digest
import json
from pathlib import Path
from secrets import token_bytes

from .budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from .errors import ResultClosedError, ResultFormatError


MERGE_FAN = 16  # 封口后最多留下的文件数，也是回读时同时打开的文件数上限。
_READER_COST = 1048576  # 合并回读时每个打开的文件按这个数额预约内存（文件缓冲与当前一行）；行上限更大时按行上限加缓冲。
ROW_BYTES = 65536  # 每行JSON的默认字节上限。
MAX_ROW_BYTES = 16 * 1048576  # 行上限最多可以放大到这么多。
_ROW_SLACK = 536  # append()按行上限减去这么多核对记录：写盘时的一行还要带键与序号。


def _row_order(row: tuple) -> tuple:
    """取一行的排序依据。参数: row为(键, 追加序号, 记录)。返回: (键, 追加序号)。异常: 无。"""
    return row[0], row[1]


class FrameSort:
    """拥有一个新目录、最多64行缓冲和若干按键有序的文件；封口后只允许顺序回读。

    building时_run_stream是正在写的文件（没有时为None），_run_rows是它已有的行数，_run_last是它最后一行的排序依据；
    sealed后文件为“{level}-0.jsonl”至“{level}-{runs-1}.jsonl”，每个文件内按（键、追加序号）有序，不超过MERGE_FAN个。
    """

    def __init__(self,path,budget,*,check_cancel=None,buffer_rows=64,integrity=True,row_bytes: int = ROW_BYTES):
        """预约并创建暂存。参数: path新目录、budget、取消回调及批行数；row_bytes为每行JSON的字节上限，默认64 KiB，
        导出索引在一份导出文件很多时放大（EXPORT-SPLIT-01），回读时每个打开的文件按它预约内存。返回: owner。异常: 配置/预算/I/O错。
        """
        if type(buffer_rows) is not int or not 1<=buffer_rows<=64:
            raise ValueError('The frame sort buffer needs 1 to 64 rows')
        if type(integrity) is not bool: raise TypeError("integrity must be bool")
        if type(row_bytes) is not int or not ROW_BYTES<=row_bytes<=MAX_ROW_BYTES:
            raise ValueError('The frame sort row limit must be an integer from 64 KiB to 16 MiB')
        self.row_bytes=row_bytes
        self.integrity=integrity
        self.path=Path(path); self._budget=budget; self.check_cancel=check_cancel
        self._held_cost=self._fixed_cost=self._buffer_cost=0
        self.buffer_rows=buffer_rows; self.buffer=[]; self.handles=[]
        self._closed=False; self.state='building'; self.count=self.runs=0
        self.level=0; self.secret=None; self.cursor=None; self.pending_file=None
        self._run_stream=None; self._run_rows=0; self._run_last=None; self._read_cost=0
        try:
            # 两路解码树/编码/缓冲及句柄均有固定工作空间，实际行缓冲另计。
            _reserve_owned_ram(self,6*1048576,'_fixed_cost')
            self.path.mkdir(parents=True,exist_ok=False); self.secret=token_bytes(32) if integrity else None
        except BaseException as error:
            _cleanup_owner(self,error,'frame_sort_cleanup_owner','frame sort setup')
            raise

    def _check(self):
        """在有界I/O间检查取消。参数: 无。返回: None。异常: 关闭或取消。
        """
        if self._closed:
            raise ResultClosedError('The frame sort is closed')
        if self.check_cancel is not None:
            self.check_cancel()

    def _open(self,path,mode):
        """登记真实句柄后交付。参数: path、模式。返回: 文件。异常: 打开或登记失败。
        """
        self.pending_file=path.open(mode,buffering=65536)
        stream=self.pending_file
        self.handles.append(stream); self.pending_file=None
        return stream

    def _close_file(self,stream):
        """关闭成功才撤销登记。参数: stream实际流。返回: None。异常: 关闭错保责任。
        """
        _close_file_handle(stream); self.handles.remove(stream)

    def _mac(self,path,index,body):
        """把完整行绑定当前run及顺序。参数: path/index/body。返回: 64字节摘要。异常: 原类型错。
        """
        digest=blake2b(key=self.secret,digest_size=32)
        digest.update(path.name.encode('ascii')); digest.update(str(index).encode('ascii'))
        digest.update(b'\0'); digest.update(body)
        return digest.hexdigest().encode('ascii')

    def _write(self,stream,index,packet):
        """有界编码并实写一行。参数: stream/index/packet。返回: None。异常: 配额/超行/写入错。
        """
        self._check()
        body=json.dumps(packet,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
        if len(body)>self.row_bytes:
            raise ResultFormatError('A frame sort row is longer than the limit')
        payload=(self._mac(Path(stream.name),index,body)+b' ' if self.integrity else b'')+body+b'\n'
        self._budget.reserve_spool(len(payload))
        position=0
        while position<len(payload):
            written=stream.write(payload[position:])
            if type(written) is not int or not 0<written<=len(payload)-position:
                raise OSError('Writing the frame sort made no progress')
            position+=written

    def _read(self,path):
        """逐行核完整性，必须读到合法结束记录。参数: path本次run。返回: 记录生成器。异常: 改写/截断/关闭错。
        """
        stream=self._open(path,'rb'); index=0; primary=None
        try:
            while True:
                # 一行最长为行上限加换行，带摘要时再加64字节摘要与一个空格；多读两字节以便认出超长行。
                self._check(); raw=stream.readline(self.row_bytes+68)
                if (not raw.endswith(b'\n') or len(raw)>(self.row_bytes+66 if self.integrity else self.row_bytes+1)
                        or self.integrity and raw[64:65]!=b' '):
                    raise ResultFormatError('A frame sort row is cut off or too long')
                body=raw[65:-1] if self.integrity else raw[:-1]
                if self.integrity and not compare_digest(raw[:64],self._mac(path,index,body)):
                    raise ResultFormatError('Frame sort row content or order was changed')
                packet=json.loads(body)
                if type(packet) is dict:
                    if packet!={'end':index} or stream.read(1):
                        raise ResultFormatError('The frame sort end record does not match')
                    return
                if type(packet) is not list or len(packet)!=3 or type(packet[0]) is not list:
                    raise ResultFormatError('Invalid frame sort row structure')
                index+=1
                yield (tuple(packet[0]),packet[1],packet[2])
        except BaseException as error:
            primary=error
            raise
        finally:
            # 校验/取消是主错误；关闭错误只能附注，真实句柄保owner供再次close。
            try:
                self._close_file(stream)
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('Closing the frame sort read-back needs recovery: '+repr(cleanup))

    def append(self,key,packet):
        """预约后缓冲一条。参数: key有限同类型标量tuple、packet有限JSON对象。返回: None。异常: 结构/预算/I/O错。
        """
        self._check()
        if self.state!='building' or type(key) is not tuple or len(key)>32 or any(type(v) not in (int,str) for v in key):
            raise ValueError('The frame sort needs the building state and finite scalar keys')
        encoded=json.dumps(packet,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
        if len(encoded)>self.row_bytes-_ROW_SLACK:
            raise ResultFormatError('A frame record is too large for a sort row')
        # JSON往返冻结调用者数据，避免追加后修改改变尚未写盘的结果。
        _reserve_owned_ram(self,4096+len(encoded)*32,'_buffer_cost')
        self.buffer.append((key,self.count,json.loads(encoded))); self.count+=1
        if len(self.buffer)>=self.buffer_rows:
            self._flush()

    def _finish_run(self):
        """给正在写的文件写结束标记并关闭。参数: 无。返回: None。异常: 写入/配额/关闭错。
        """
        stream=self._run_stream
        if stream is not None:
            self._write(stream,self._run_rows,{'end':self._run_rows})
            self._close_file(stream); self._run_stream=None

    def _flush(self):
        """稳定排序有限缓冲并写盘：能接在当前文件后面就接着写，否则另起一个文件。参数: 无。返回: None。异常: 排序/I/O/配额错。
        """
        if not self.buffer:
            return
        self.buffer.sort(key=_row_order)
        stream=self._run_stream
        # 当前文件须保持有序：缓冲里最小的一行早于它的最后一行时，结束它并另起一个。
        if stream is None or _row_order(self.buffer[0])<self._run_last:
            self._finish_run()
            stream=self._open(self.path/f'0-{self.runs}.jsonl','xb')
            self._run_stream=stream; self._run_rows=0; self.runs+=1
        for packet in self.buffer:
            self._write(stream,self._run_rows,packet); self._run_rows+=1
        self._run_last=_row_order(self.buffer[-1]); self.buffer.clear()
        _release_owned_ram(self,self._buffer_cost,'_buffer_cost')

    def _merge(self,left,right,target):
        """只保两路当前行进行稳定归并。参数: 两个run及新目标。返回: None。异常: 输入校验/写入/关闭错。
        """
        first=self._read(left); second=self._read(right) if right is not None else iter(())
        stream=self._open(target,'xb'); count=0; primary=None
        try:
            a=next(first,None); b=next(second,None)
            while a is not None or b is not None:
                choose_first=b is None or a is not None and (a[0],a[1])<=(b[0],b[1])
                row=a if choose_first else b
                self._write(stream,count,row); count+=1
                if choose_first:
                    a=next(first,None)
                else:
                    b=next(second,None)
            self._write(stream,count,{'end':count}); self._close_file(stream)
        except BaseException as error:
            primary=error
            raise
        finally:
            cleanup_error=None
            for reader in (first,second):
                close=getattr(reader,'close',None)
                if close is not None:
                    try:
                        close()
                    except BaseException as cleanup:
                        cleanup_error=cleanup_error or cleanup
            if cleanup_error is not None:
                if primary is None:
                    raise cleanup_error
                primary.add_note('Closing the frame merge cursor needs recovery: '+repr(cleanup_error))

    def seal(self):
        """结束写入；文件多于MERGE_FAN个时两两归并到不超过它，空输入也有完整结束记录。参数: 无。返回: None。异常: 输入/预算/取消/I/O错。
        """
        self._check()
        if self.state!='building':
            raise ResultClosedError('The frame sort cannot be sealed twice')
        self._flush(); self._finish_run()
        if not self.runs:
            stream=self._open(self.path/'0-0.jsonl','xb')
            self._write(stream,0,{'end':0}); self._close_file(stream); self.runs=1
        while self.runs>MERGE_FAN:
            for index in range(0,self.runs,2):
                self._merge(self.path/f'{self.level}-{index}.jsonl',
                    self.path/f'{self.level}-{index+1}.jsonl' if index+1<self.runs else None,
                    self.path/f'{self.level+1}-{index//2}.jsonl')
            self.level+=1; self.runs=(self.runs+1)//2
        self.state='sealed'

    def replay(self):
        """打开一个按（键、追加序号）有序的完整回读；可多次调用，每次从头读。

        参数: 无。返回: (key,序号,记录)生成器，调用方负责close()。异常: 未封口或已关闭时ResultClosedError；
            读取中的校验、预算、I/O错在迭代时抛出。
        只有一个文件时直接顺序读；有多个文件时各开一个读取游标按序合并，期间按文件数预约内存，生成器结束或被关闭时归还。
        """
        self._check()
        if self.state!='sealed':
            raise ResultClosedError('The frame sort is not sealed')
        return self._replay()

    def _replay(self):
        """replay()的生成器本体。参数: 无。返回: 生成器。异常: 同replay()。
        """
        readers=[self._read(self.path/f'{self.level}-{index}.jsonl') for index in range(self.runs)]
        primary=None; reserved=0
        try:
            if len(readers)==1:
                yield from readers[0]
            else:
                # 几个回读同时打开时各自的数额累加在同一个槽里；reserved记下本次实际入账的那一笔，结束时只还这一笔。
                before=self._read_cost
                try:
                    _reserve_owned_ram(self,max(_READER_COST,self.row_bytes+65536)*len(readers),'_read_cost')
                finally:
                    reserved=self._read_cost-before
                yield from merge(*readers,key=_row_order)
        except BaseException as error:
            primary=error
            raise
        finally:
            cleanup_error=None
            for reader in readers:
                try:
                    reader.close()
                except BaseException as cleanup:
                    cleanup_error=cleanup_error or cleanup
            # close()已经把整个槽还清时不再重复归还。
            if reserved and not self._closed:
                _release_owned_ram(self,reserved,'_read_cost')
            if cleanup_error is not None:
                if primary is None:
                    raise cleanup_error
                primary.add_note('Closing the frame sort read-back cursor needs recovery: '+repr(cleanup_error))

    def rows(self):
        """交付单一可关闭回读游标。参数: 无。返回: (key,序号,记录)生成器。异常: 非sealed或已有游标。
        """
        self._check()
        if self.state!='sealed' or self.cursor is not None:
            raise ResultClosedError('The frame sort is not sealed, or its cursor was already handed out')
        self.cursor=self._replay()
        return self.cursor

    def close(self):
        """关闭全部实际文件后释放自有预算；保暂存供诊断。参数: 无。返回: None。异常: 原关闭/释放错可重试。
        """
        if self._closed:
            return
        if self.cursor is not None:
            self.cursor.close(); self.cursor=None
        if self.pending_file is not None:
            _close_file_handle(self.pending_file); self.pending_file=None
        while self.handles:
            self._close_file(self.handles[-1])
        self._run_stream=None
        self.buffer.clear(); self.secret=None
        _release_owned_ram(self,self._read_cost,'_read_cost')
        _release_owned_ram(self,self._buffer_cost,'_buffer_cost')
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost'); self._closed=True
