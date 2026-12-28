"""只为需要回看范围的消费者保存计算值，一份实际时间和必要有效截止。

同一表达式/条件/驱动可共享此文件。最后一点留在内存，便于非驱动失效更新
它的截止；其余记录定长保存，可二分定位而无需全量核验或JSON重建。
按列驱动（PERF-COL-01阶段C）用append_columns一次写入一批点、用column_blocks按块读出一段范围；
文件里的记录格式与逐点入口相同，两种入口可以混用。
改写报文时（CAN-TOOLS-04/D2）用read_columns按下标读出一段，各种值类型都可以。
"""
from struct import Struct
import numpy as np
from tempfile import TemporaryFile
from ..core.numeric import ScalarValue
from ..core.types import SignalDType as D,QualityFlag as Q
from ..results.errors import ResultClosedError
from ..results.spool import _reserve_owned_ram,_release_owned_ram,_cleanup_owner
from ..results.budget import _close_file_handle


class RecordValueHistory:
    """拥有单个必要临时文件和最后一个计算点；没有原帧、原文或第二时间轴。"""

    def __init__(self,budget,path,dtype,conditioned=False,*,sample_updates=False,labels=()):
        """预付有限读写状态，不立即建文件。

        参数: 预算/专用路径/值类型/条件开关；sample_updates按需存真实更新标志，labels共享枚举域。
        返回: owner。异常: 原构造错。
        """
        self._budget,self._path,self._dtype,self._conditioned=budget,path,dtype,conditioned
        self._sample_updates,self._labels=sample_updates,labels
        self._held_cost=self._fixed_cost=0
        self._file=self._last=None
        self._count=0
        self._closed=self._failed=False
        try:
            _reserve_owned_ram(self,65536,'_fixed_cost')
            if type(sample_updates) is not bool:raise TypeError('The sample flag switch must be bool')
            if dtype is D.ENUM:
                if type(labels) is not tuple or not labels:raise ValueError('Enum history needs shared labels')
                _reserve_owned_ram(self,4096+sum(1024+64*len(label) for label in labels),'_fixed_cost')
            code={D.FLOAT64:'d',D.INT64:'q',D.UINT64:'Q',D.BOOL:'?',D.ENUM:'I'}[dtype]
            self._codec=Struct('>q'+code+'?Iq?'+('??Iq?' if conditioned else '')+('?' if sample_updates else ''))
            # 与_codec逐字段相同的数组布局（大端、无填充），供按列读写；只有FLOAT64与BOOL值提供。
            self._layout=None
            if dtype in (D.FLOAT64,D.BOOL):
                fields=[('t','>i8'),('v','>f8' if dtype is D.FLOAT64 else '?'),('ok','?'),('q','>u4'),('d','>i8'),('hd','?')]
                if conditioned:fields+=[('c','?'),('cok','?'),('cq','>u4'),('cd','>i8'),('chd','?')]
                if sample_updates:fields+=[('u','?')]
                self._layout=np.dtype(fields)
                if self._layout.itemsize!=self._codec.size:raise ValueError('The calculation history array layout does not match the record format')
        except BaseException as error:
            _cleanup_owner(self,error,'record_value_history_cleanup_owner','calculation history setup')
            raise

    @property
    def count(self):
        """含内存末点的记录数。参数: 无。返回: int。异常: 无。"""
        return self._count+(self._last is not None)

    @property
    def last_time(self):
        """最后真实驱动时刻。参数: 无。返回: int或None。异常: 无。"""
        return None if self._last is None else self._last[0]

    def _open(self):
        """拒绝失败/关闭后使用。参数: 无。返回: None。异常: ResultClosedError。"""
        if self._closed or self._failed:
            raise ResultClosedError('The calculation history is closed or failed')

    def append(self,row,condition=None,*,actual_update=False):
        """写前一点并留下新点；输入是本执行器已验证的求值结果。

        参数: row(time,ScalarValue,deadline)，condition为同样三元组或None；actual_update标识真实值更新。
        返回: None。异常: 顺序/短写/预算错误，失败后只能清理。
        """
        self._open()
        try:
            if type(actual_update) is not bool:raise TypeError('The real update flag must be bool')
            time,value,deadline=row
            if self._last is not None and time<=self._last[0]:
                raise ValueError('Calculation history times must increase')
            self._store_last()
            self._last=(time,value,deadline,None if condition is None else condition[1],
                        None if condition is None else condition[2])+((actual_update,) if self._sample_updates else ())
        except BaseException:
            self._failed=True
            raise

    def _store_last(self):
        """把留在内存的最后一点写入文件；没有时不做事。参数: 无。返回: None。异常: 短写或预算错误。"""
        if self._last is None:
            return
        if self._file is None:
            self._file=TemporaryFile(mode='w+b',dir=self._path,prefix='calculation-values-')
        t,v,d,c,cd=self._last[:5]
        number=self._labels.index(v.value) if self._dtype is D.ENUM and v.valid else v.value if v.valid else 0
        # 本执行私有暂存中的高位携带部分状态，永不混入 ScalarValue 的有效性质量。
        fields=(t,number,v.valid,int(v.quality) | (int(v.partial)<<31),d or 0,d is not None)
        if self._conditioned:
            fields+=(bool(c.value) if c.valid else False,c.valid,int(c.quality) | (int(c.partial)<<31),cd or 0,cd is not None)
        if self._sample_updates:fields+=(self._last[5],)
        payload=self._codec.pack(*fields)
        self._budget.reserve_spool(len(payload))
        self._file.seek(0,2)
        if self._file.write(payload)!=len(payload):
            raise OSError('The calculation history was not fully written')
        self._count+=1

    def append_columns(self,times,value,last,*,condition=None,updates=None):
        """按列追加一批点；文件内容和留在内存的末点与把这些点依次交给append、其间穿插expire_at相同。

        参数: times为严格递增的int64数组，且晚于已有末点。
            value为(valid, quality, values, has_deadline, deadlines)五个等长数组；quality在有效处为0；
            截止已并入各点之后、下一点之前的失效通知。condition为None或条件的同形五个数组（values为bool）。
            updates为None或各点“是否真实更新”的bool数组；condition、updates须与构造时的开关一致。
            last为本批最后一点的行(time, ScalarValue, 截止, 条件ScalarValue或None, 条件截止[, 真实更新])，
            留在内存，之后的expire_at照常作用于它。
        返回: None。异常: ValueError为值类型不支持按列、开关不一致或时间不递增；短写、预算错误；失败后只能清理。
        """
        self._open()
        try:
            if (self._layout is None or (condition is not None)!=self._conditioned
                    or (updates is not None)!=self._sample_updates):
                raise ValueError('The calculation history does not support column input, or the condition or sample flags do not match its setup')
            count=len(times)
            if not count:
                return
            if (self._last is not None and int(times[0])<=self._last[0]
                    or count>1 and not bool((times[1:]>times[:-1]).all()) or last[0]!=int(times[-1])):
                raise ValueError('Calculation history times must increase')
            # 先把原来留在内存的末点写入，再整批写入本批除末点以外的点。
            self._store_last()
            if count>1:
                records=np.zeros(count-1,dtype=self._layout)
                valid,quality,values,has_deadline,deadlines=(item[:-1] for item in value)
                records['t']=times[:-1]
                # 无效点的取值不使用，统一写0，与逐点入口相同。
                records['v']=np.where(valid,values,0) if self._dtype is D.FLOAT64 else valid & values.astype(bool)
                records['ok'],records['q']=valid,quality
                records['d'],records['hd']=np.where(has_deadline,deadlines,0),has_deadline
                if self._conditioned:
                    valid,quality,values,has_deadline,deadlines=(item[:-1] for item in condition)
                    records['c'],records['cok'],records['cq']=valid & values.astype(bool),valid,quality
                    records['cd'],records['chd']=np.where(has_deadline,deadlines,0),has_deadline
                if self._sample_updates:
                    records['u']=updates[:-1]
                payload=records.tobytes()
                self._budget.reserve_spool(len(payload))
                if self._file is None:
                    self._file=TemporaryFile(mode='w+b',dir=self._path,prefix='calculation-values-')
                self._file.seek(0,2)
                if self._file.write(payload)!=len(payload):
                    raise OSError('The calculation history was not fully written')
                self._count+=count-1
            self._last=last
        except BaseException:
            self._failed=True
            raise

    def column_blocks(self,start_ns,end_ns,limit=65536):
        """按rows的同一范围规则，把范围两侧及其中的记录分块读成数组。

        参数: start_ns、end_ns为实际起止；limit为每块最多的记录数（正int）。
        返回: 迭代器，每项为(times, value, condition, last)：times为int64数组；value、condition为
            (valid, quality, values, has_deadline, deadlines)五个数组，无条件时condition为None；
            last为本块最后一条记录的行(time, ScalarValue, 截止, 条件ScalarValue或None, 条件截止)。
            值类型不支持按列、或范围内有带部分标记的记录时返回None，调用方改用rows。
        异常: 原读取错误；limit不合法时ValueError。不读样本更新标志：需要它的统计走逐点入口。
        """
        self._open()
        if type(limit) is not int or limit<=0:
            raise ValueError('The block limit must be a positive integer')
        if self._layout is None or not self.count:
            return None
        first=self.lower(start_ns)
        if first==self.count or first>0 and self.at(first)[0]>start_ns:
            first-=1
        last=min(self.count-1,self.lower(end_ns))
        # 只有变换会产生部分标记；按列驱动不处理带变换的计划，这里遇到即退回逐点。
        if last==self._count and (self._last[1].partial or self._last[3] is not None and self._last[3].partial):
            return None
        # 整数纳秒时长转float64须无损：范围跨度达到2的53次方纳秒（约104天）时退回逐点。
        if self.at(last)[0]-self.at(first)[0]>=1<<53:
            return None
        return self._blocks(first,last,limit)

    def _blocks(self,first,last,limit):
        """column_blocks的实际读取。参数: 首末记录下标（含）与分块上限。返回: 生成器。异常: 短读或带部分标记的记录。"""
        from .record_point_buffer import RecordPointBuffer
        index=first
        while index<=last:
            stop=min(last+1,index+limit)
            stored=min(stop,self._count)
            parts=[]
            if stored>index:
                self._file.seek(index*self._codec.size)
                payload=self._file.read((stored-index)*self._codec.size)
                if len(payload)!=(stored-index)*self._codec.size:
                    raise ValueError('The calculation history was not fully read')
                records=np.frombuffer(payload,dtype=self._layout)
                if (records['q']>>31).any() or self._conditioned and (records['cq']>>31).any():
                    raise ValueError('Reading by column found a record with a partial flag')
                parts.append((records['t'].astype(np.int64),
                    (records['ok'],records['q'].astype(np.uint16),records['v'].astype(np.float64 if self._dtype is D.FLOAT64 else bool),
                     records['hd'],records['d'].astype(np.int64)),
                    None if not self._conditioned else (records['cok'],records['cq'].astype(np.uint16),records['c'],
                     records['chd'],records['cd'].astype(np.int64))))
            if stop>stored:
                # 留在内存的末点接在文件记录之后。
                row=self._last
                def single(scalar,deadline):
                    """把一个标量和截止做成长度为1的五个数组。参数: ScalarValue与截止。返回: tuple。异常: 无。"""
                    valid,quality,number,has_deadline,moment=RecordPointBuffer._row_columns(scalar,deadline)
                    return (np.array([valid],dtype=bool),np.array([quality],dtype=np.uint16),
                            np.array([number],dtype=np.float64 if scalar.dtype is D.FLOAT64 else bool),
                            np.array([has_deadline],dtype=bool),np.array([moment],dtype=np.int64))
                parts.append((np.array([row[0]],dtype=np.int64),single(row[1],row[2]),
                              None if not self._conditioned else single(row[3],row[4])))
            times=np.concatenate([part[0] for part in parts])
            value=tuple(np.concatenate([part[1][slot] for part in parts]) for slot in range(5))
            condition=(None if not self._conditioned else
                       tuple(np.concatenate([part[2][slot] for part in parts]) for slot in range(5)))
            yield times,value,condition,self.at(stop-1)[:5]
            index=stop

    def read_columns(self,first: int,stop: int) -> tuple:
        """按下标读出一段记录的时间、值与失效时刻，各种值类型都可以；不读条件与样本更新标志。

        参数: first (int): 第一条记录的下标；stop (int): 最后一条之后的下标，first小于stop，都在记录数以内。
        返回: (时间int64; 值，float64、int64、uint64或bool，枚举为文字在labels里的序号int64，无效处为0; 有效bool;
            失效时刻int64，没有时为int64最大值)四个等长数组。
        异常: IndexError为下标越界；ValueError为文件短读；已关闭或失败时ResultClosedError。
        """
        self._open()
        if not 0<=first<stop<=self.count:
            raise IndexError('Calculation history index out of range')
        kind={D.FLOAT64:'f8',D.INT64:'i8',D.UINT64:'u8',D.BOOL:'?',D.ENUM:'u4'}[self._dtype]
        # 只取记录开头的几项，其余字节（条件、更新标志）由itemsize跳过。
        size=np.dtype('?' if kind=='?' else '>'+kind).itemsize
        layout=np.dtype({'names':['t','v','ok','d','hd'],'formats':['>i8','?' if kind=='?' else '>'+kind,'?','>i8','?'],
                         'offsets':[0,8,8+size,13+size,21+size],'itemsize':self._codec.size})
        stored=min(stop,self._count)
        records=np.zeros(stop-first,dtype=layout)
        if stored>first:
            self._file.seek(first*self._codec.size)
            payload=self._file.read((stored-first)*self._codec.size)
            if len(payload)!=(stored-first)*self._codec.size:
                raise ValueError('The calculation history was not fully read')
            records[:stored-first]=np.frombuffer(payload,dtype=layout)
        if stop>stored:
            # 留在内存的末点。
            time,value,deadline=self._last[:3]
            number=(self._labels.index(value.value) if self._dtype is D.ENUM else value.value) if value.valid else 0
            records[-1]=(time,number,value.valid,deadline or 0,deadline is not None)
        ends=np.where(records['hd'],records['d'],np.iinfo(np.int64).max).astype(np.int64)
        native={D.FLOAT64:np.float64,D.UINT64:np.uint64,D.BOOL:bool}.get(self._dtype,np.int64)
        return records['t'].astype(np.int64),records['v'].astype(native),records['ok'].astype(bool),ends

    def expire_at(self,time_ns,*,condition=False):
        """非驱动失效只裁最后点，不添加假记录。参数: 实际截止/条件标识。返回: None。异常: 时间回退。"""
        self._open()
        if self._last is None:
            return
        if time_ns<self._last[0]:
            raise ValueError('The calculation history end goes backwards')
        index=4 if condition else 2
        old=self._last[index]
        self._last=self._last[:index]+(time_ns if old is None else min(old,time_ns),)+self._last[index+1:]

    def at(self,index):
        """读取一个实际记录，不全量扫描。参数: 已登记索引。返回: 点及条件五元组。异常: 越界/短读。"""
        self._open()
        if not 0<=index<self.count:
            raise IndexError('Calculation history index out of range')
        if index==self._count:
            return self._last
        self._file.seek(index*self._codec.size)
        payload=self._file.read(self._codec.size)
        if len(payload)!=self._codec.size:
            raise ValueError('The calculation history was not fully read')
        fields=self._codec.unpack(payload)
        t,v,valid,quality,deadline,has_deadline=fields[:6]
        value=ScalarValue((self._labels[v] if self._dtype is D.ENUM else v) if valid else None,
                         self._dtype,valid,Q(quality & 0x7fffffff),self._labels,partial=bool(quality>>31))
        selected=selected_deadline=None
        if self._conditioned:
            c,valid,quality,selected_deadline,has_end=fields[6:11]
            selected=ScalarValue(c if valid else None,D.BOOL,valid,Q(quality & 0x7fffffff),partial=bool(quality>>31))
            if not has_end:
                selected_deadline=None
        return (t,value,deadline if has_deadline else None,selected,selected_deadline)+((fields[-1],) if self._sample_updates else ())

    def lower(self,time_ns):
        """二分首个不早于time_ns的索引。参数: 实际时间。返回: int。异常: 原读取错。"""
        lo,hi=0,self.count
        while lo<hi:
            mid=(lo+hi)//2
            if self.at(mid)[0]<time_ns:
                lo=mid+1
            else:
                hi=mid
        return lo

    def rows(self,start_ns,end_ns):
        """只借出范围两侧及其中的记录，保留裁剪分母。参数: 实际起止。返回: 迭代器。异常: 原读取错。"""
        self._open()
        if not self.count:
            return
        first=self.lower(start_ns)
        if first==self.count or first>0 and self.at(first)[0]>start_ns:
            first-=1
        last=min(self.count-1,self.lower(end_ns))
        for index in range(first,last+1):
            yield self.at(index)

    @property
    def closed(self):
        """返回自有资源关闭状态。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """关闭必要文件并退款，不碰原输入。参数: 无。返回: None。异常: 原关闭错，可重试。"""
        if self._closed:
            return
        if self._file is not None:
            _close_file_handle(self._file)
            self._file=None
        self._last=None
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost')
        self._closed=True
