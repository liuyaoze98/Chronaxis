"""拥有本次新增导出目录及有界索引，发布时只复制并核对实际文件。

每个导出默认至多16个普通文件（按源文件分开写出的报文导出为源文件数加1，EXPORT-SPLIT-01）；片段数量增长只增加磁盘索引，不积累路径列表。
仅请求完整性诊断时保存摘要；复制沿必要读取计算，普通运行核文件身份与大小。
"""

from pathlib import Path
from ..core.validation import require_text
import os
import stat
from hashlib import sha256
import json
from .frame_sort import FrameSort
from .budget import _reserve_owned_ram,_release_owned_ram,_cleanup_owner
from .errors import ResultClosedError,ResultFormatError
from .raw_exports import _write_all


class ArtifactExportStore:
    """保存一次会话的信号/报文导出及独立清单，不借用原数据reader。"""

    def __init__(self,budget,path,session_id,device_label,*,integrity=True,row_bytes: int = 65536):
        """创建独占目录及索引。参数: 预算/path/会话/设备；row_bytes为索引每行（一份导出的登记）的字节上限，
        默认64 KiB；按源文件分开写出时一份导出可有上千个文件，由调用方按文件数放大（EXPORT-SPLIT-01）。
        返回: owner。异常: 配置/IO/预算错。
        """
        if type(integrity) is not bool: raise TypeError('integrity must be bool')
        self._integrity=integrity; self.index_info=None
        self._budget=budget; self.path=Path(path); self.session_id=session_id; self.device_label=device_label
        self._held_cost=self._fixed_cost=0; self._sort=None; self._input=self._output=self._index=self._cursor=None
        self.count=0; self.state='building'; self._closed=False
        # 已预留、尚未登记的导出序号：目录稍后才写出的导出（直接导出在读取结束后一趟写出）先占住序号，保持编号与请求先后一致。
        self._reserved=set()
        try:
            require_text(device_label, 'device_label')
            _reserve_owned_ram(self,524288,'_fixed_cost')
            self.path.mkdir(parents=True,exist_ok=False)
            try:
                self._sort=FrameSort(self.path/'inventory',budget,integrity=integrity,row_bytes=row_bytes)
            except BaseException as error:
                self._sort=getattr(error,'frame_sort_cleanup_owner',None); raise
        except BaseException as error:
            _cleanup_owner(self,error,'artifact_export_store_cleanup_owner','export index setup'); raise

    @property
    def closed(self):
        """读取真实关闭状态。参数: 无。返回: bool。异常: 无。
        """
        return self._closed

    @property
    def owned_ram(self):
        """汇总本仓及索引实际费用供父层核账。参数: 无。返回: bytes。异常: 无。
        """
        return self._held_cost+(0 if self._sort is None else self._sort._held_cost)

    def next_path(self):
        """提供当前导出独占子目录。参数: 无。返回: Path。异常: 非building。
        """
        if self._closed or self.state!='building':
            raise ResultClosedError('No more entries can be added to the export index')
        return self.path/f'export-{self.count:08d}'

    def reserve(self):
        """为稍后才写出的一份导出预留序号与目录位置。参数: 无。返回: (序号, 尚不存在的目录Path)。异常: 非building。

        预留的序号必须在seal()之前用append(..., index=序号)登记；其间其他导出照常取得后面的序号。
        """
        path=self.next_path(); index=self.count
        self._reserved.add(index); self.count+=1
        return index,path

    def _close_slot(self,slot):
        """真实close成功后撤槽。参数: slot责任名。返回: None。异常: 原close错，保槽重试。
        """
        owner=getattr(self,slot)
        if owner is not None:
            owner.close(); setattr(self,slot,None)

    @staticmethod
    def _identity(path):
        """取得普通文件的替换/修改标识。参数: Path。返回: 四整数tuple。异常: 链接/非普通文件/IO。"""
        info=path.lstat()
        if path.is_symlink() or not stat.S_ISREG(info.st_mode):
            raise ResultFormatError('Exported content must be a regular file')
        return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)

    def _file(self,path,destination=None,expected=None,identity=None):
        """必要复制时才读内容；请求摘要则在同次读取计算。参数: 路径/目标/大小摘要/身份。返回: 大小和可选摘要。"""
        block = None
        try:
            if self._input is not None or self._output is not None:
                raise ResultClosedError('An exported file still has an open handle')
            before=self._identity(path)
            # 摘要模式会核实际内容，允许修复为原字节后重试；普通模式没有内容依据，仍拒身份变化。
            if identity is not None and tuple(identity)!=before and not self._integrity:
                raise ResultFormatError('An exported file was replaced or changed')
            if expected is not None and before[2]!=expected[0]:
                raise ResultFormatError('An exported file size differs from the record')
            if destination is None and not self._integrity:
                return before[2],None
            self._input=path.open('rb',buffering=0)
            opened=os.fstat(self._input.fileno())
            if (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns)!=before:
                raise ResultFormatError('An exported file changed while it was being opened')
            if destination is not None:
                self._output=destination.open('xb',buffering=0)
            digest=sha256() if self._integrity else None; count=0
            while True:
                block=self._input.read(65536)
                if not block: break
                count+=len(block)
                if count>before[2]: raise ResultFormatError('An exported file is larger than recorded')
                if digest is not None: digest.update(block)
                if self._output is not None:
                    self._budget.reserve_spool(len(block)); _write_all(self._output,block)
            value=None if digest is None else digest.hexdigest()
            if count!=before[2] or self._identity(path)!=before:
                raise ResultFormatError('An exported file changed while it was being read')
            if expected is not None and expected[1] is not None and value!=expected[1]:
                raise ResultFormatError('An exported file content differs from the recorded digest')
            self._close_slot('_output'); self._close_slot('_input')
            # 写成功和真实close已确认；不再把新目标整份回读一次。
            return count,value
        finally:
            # 文件槽仍由本对象的可重试关闭负责；这里只清异常帧内的当前复制块。
            block = None

    def append(self,export_type,scope,interval,*,segment_id=None,completed_files=None,index=None,max_files: int = 16,
               ascii_names: bool = True):
        """登记刚生成目录中有限文件的实际身份。参数: 类型/范围/区间/片段ID；index为reserve()预留的序号，省略时取下一个序号；
        max_files为目录里最多的文件数（默认16）；ascii_names为True时只认ASCII文件名（本程序自己起的固定名字）。
        按源文件分开写出的报文导出（EXPORT-SPLIT-01）给源文件数加1并允许非ASCII文件名，因为输出名取自源文件名。
        返回: None。异常: 文件/索引错；index不是已预留的序号为ValueError。
        """
        if type(max_files) is not int or max_files<1 or type(ascii_names) is not bool:
            raise ValueError('The export file limit must be a positive integer, and ascii_names must be bool')
        if index is None:
            path=self.next_path(); number=self.count
        else:
            self.next_path()
            if type(index) is not int or index not in self._reserved: raise ValueError('Export index was not reserved')
            path=self.path/f'export-{index:08d}'; number=index
        files=[]
        # 内部writer交出的有限事实避免登记时再次扫描；旧调用未交事实则按原开关读取。
        supplied=None if completed_files is None else {item['name']:item for item in completed_files}
        if supplied is not None and len(supplied)>max_files: raise ValueError('Too many export file entries')
        try:
            if export_type not in ('signal_csv','signal_mf4','can_frames') or scope not in ('session','segments'):
                raise ValueError('Invalid export kind or range')
            for entry in path.iterdir():
                if (len(files)>=max_files or not entry.is_file() or entry.is_symlink()
                        or ascii_names and not entry.name.isascii()):
                    raise ValueError(f'An export folder allows at most {max_files} regular files')
                identity=self._identity(entry)
                if supplied is None:
                    size,digest=self._file(entry,identity=identity)
                else:
                    fact=supplied.pop(entry.name,None)
                    if fact is None or fact['bytes']!=identity[2]:
                        raise ResultFormatError('Exported files do not match what the writer reported')
                    size,digest=fact['bytes'],fact.get('sha256') if self._integrity else None
                    if self._integrity and (type(digest) is not str or len(digest)!=64):
                        raise ResultFormatError('A digest was requested but the writer did not give one')
                files.append(dict(name=entry.name,bytes=size,_identity=identity,
                    **({} if digest is None else {'sha256':digest})))
            if supplied: raise ResultFormatError('A file reported by the writer is missing')
            if not any(f['name']=='manifest.json' for f in files):
                raise ValueError('The export has no completion manifest')
            self._sort.append((number,),dict(index=number,export_type=export_type,scope=scope,segment_id=segment_id,
                interval=None if interval is None else [interval.start_ns,interval.end_ns],
                directory=path.name,files=sorted(files,key=lambda f:f['name']),device_label=self.device_label))
            if index is None: self.count+=1
            else: self._reserved.discard(index)
        except BaseException as error:
            self.state='failed'; error.artifact_export_store_cleanup_owner=self; raise

    def seal(self):
        """封口目录索引后才允许移交。参数: 无。返回: None。异常: 状态/排序IO错。
        """
        self.next_path()
        if self._reserved: raise ResultClosedError('A reserved export index was not used')
        self._sort.seal(); self.state='sealed'

    def copy_to(self,destination):
        """逐目录复制到新发布位置，按请求在同次读取核摘要。参数: 新结果根。返回: exports.jsonl路径。异常: IO/完整性错。
        """
        if self._closed or self.state!='sealed' or self._cursor is not None or self._index is not None:
            raise ResultClosedError('The export index is not sealed, or publish resources still need recovery')
        root=Path(destination)/'exports'; root.mkdir(exist_ok=False)
        index=Path(destination)/'exports.jsonl'
        index_digest=sha256() if self._integrity else None; index_bytes=0
        self.index_info=None
        try:
            self._index=index.open('xb',buffering=0)
            self._cursor=self._sort.replay()
            count=0
            for key,sequence,record in self._cursor:
                if key!=[count] and key!=(count,):
                    raise ResultFormatError('Export index numbers are not continuous')
                if record['directory']!=f'export-{count:08d}':
                    raise ResultFormatError('Wrong folder in the export index')
                target=root/record['directory']; target.mkdir(exist_ok=False)
                for entry in record['files']:
                    name=entry['name']
                    if Path(name).name!=name or '/' in name or '\\' in name or ':' in name:
                        raise ResultFormatError('The export index has an unsafe file name')
                    self._file(self.path/record['directory']/name,target/name,
                        (entry['bytes'],entry.get('sha256')),entry['_identity'])
                    # 修改标识仅用于当前文件生命周期，不逐文件发布另一套证明。
                    del entry['_identity']
                payload=(json.dumps(record,ensure_ascii=False,allow_nan=False,sort_keys=True)+'\n').encode('utf-8')
                self._budget.reserve_spool(len(payload)); _write_all(self._index,payload); count+=1
                if index_digest is not None: index_digest.update(payload)
                index_bytes+=len(payload)
            if count!=self.count:
                raise ResultFormatError('Export index count does not match')
            self._close_slot('_cursor'); self._close_slot('_index')
            self.index_info=dict(name=index.name,bytes=index_bytes,
                **({} if index_digest is None else {'sha256':index_digest.hexdigest()}))
            return index
        except BaseException as error:
            error.artifact_export_store_cleanup_owner=self
            try:
                self.recover_copy()
            except BaseException as cleanup:
                error.add_note('Failed to clean up the export copy: '+type(cleanup).__name__)
            raise

    def recover_copy(self):
        """关闭失败发布句柄，可重新发布到另一新目录。参数: 无。返回: None。异常: 实际close错可重试。
        """
        for slot in ('_output','_input','_cursor','_index'):
            self._close_slot(slot)
        # 生成器已退出而真实close持续失败时，句柄仍登记在索引仓，重试必须处理它们。
        if self._sort is not None:
            while self._sort.handles:
                self._sort._close_file(self._sort.handles[-1])

    def close(self):
        """真实关闭索引及IO后释放自己的费用，保留磁盘。参数: 无。返回: None。异常: 原close错。
        """
        if self._closed:
            return
        self.recover_copy(); self._close_slot('_sort')
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost'); self._closed=True
