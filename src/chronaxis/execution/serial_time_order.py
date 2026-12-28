"""单进程按时间归并纯BLF分卷：在当前进程逐文件读取，在内存中归并，不起工作进程、不写暂存。

适用于`file_merge: time_order`、实际读取进程为1、全部输入为BLF的来源。每个文件各开一个
按需解码读取器（与工作进程中使用的读取器相同），堆中每个文件只留一条已读记录，
按“时间、文件列表位置、文件内序号”出堆，与ParallelCANDecodeRead的暂存归并排序键相同。
交出的记录与暂存归并经数据块编码再还原后的记录逐字段相同；元数据同样经过一次编码与还原。

与暂存归并的差别：
- 帧数、解码次数和首末时间按已读部分汇总，全部文件读完后与暂存归并相同。纯BLF每个文件内
  参与首末统计的帧都已检查顺序，所以各文件读到首条记录后，最早时间即为全来源最早时间。
- 单个文件读取出错时，按工作进程原有格式“路径: 类型: 原因”报出；多个文件同时有错时，
  按时间交错读取，先报出的可能不是文件列表中最靠前的那一个。
- 读取器直接使用共享预算，不再预付工作进程子账本和每文件8MiB的归并块空间。
"""
import heapq
from dataclasses import replace

from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import BudgetExceededError
from ..sources.blf import BLFSpec
from ..sources.mdf import MDFSpec, first_times
from ..sources.models import freeze_metadata
from ..sources.protocol import SourceReadError
from .can_block_codec import decode_metadata, encode_metadata
from .history import _metadata_bytes
from .parallel_can_decode import _with_position
from .parallel_can_worker import RECORD_RAM_LIMIT, plain


def serial_time_order(inputs: tuple, file_merge: str, process_count: int) -> bool:
    """判断一个来源是否改用单进程内存归并。

    参数:
        inputs (tuple): 来源展开后的逐文件声明或路径；BLFSpec、MDFSpec或以.blf结尾的路径才适用。
        file_merge (str): 来源的文件归并方式。
        process_count (int): 配置的读取进程上限。
    返回: bool；按时间归并、实际读取进程为1且全部输入为BLF、MF4时为True。
    异常: 无。
    """
    if file_merge != 'time_order' or not inputs or min(process_count, len(inputs)) != 1:
        return False
    return all(type(item) in (BLFSpec, MDFSpec) or str(getattr(item, 'path', item)).lower().endswith('.blf') for item in inputs)


class SerialTimeOrderDecodeRead:
    """拥有逐文件读取器、一个最多每文件一条记录的堆和冻结元数据；文件EOF不结束来源。"""

    def __init__(self, spec: 'CANTextSpec', budget: 'ResourceBudget', signals: tuple, *, process_count: int,
                 work_dir: 'Path', emit_frame_ids: 'Iterable[int] | None' = None, **options) -> None:
        """保存冻结文件任务，不读输入。

        参数:
            spec (CANTextSpec): 来源声明，inputs全部是BLF或MF4文件。
            budget (ResourceBudget): 共享账本。
            signals (tuple): 读取器需要的信号声明。
            process_count (int): 配置的读取进程上限；本类只在实际为1时使用，此处仅核对。
            work_dir (Path): 运行目录；本类不写暂存，保留参数以与并行入口一致。
            emit_frame_ids (Iterable | None): 交付的目标报文ID。
            options (dict): 其余按需解码选项，原样交给每个文件的读取器。
        返回: None。异常: 不适用的来源ValueError；预算错误附text_can_cleanup_owner。
        """
        if not serial_time_order(spec.inputs, spec.file_merge, process_count):
            raise ValueError('Single-process in-memory merging is only for BLF and MF4 time merging with one read process')
        self.spec, self._budget, self.signals = spec, budget, signals
        self._options = dict(options, emit_frame_ids=emit_frame_ids)
        # 重采样导出借给读取器的DBC对象（FrameDBCContext）是运行期对象，不是声明：估算声明大小时不计入，
        # 建立各文件读取器时照常交给它们共用（BUG-RESAMPLE-002；多进程读取器同样先取出再估算）。
        self._context = self._options.pop('database_context', None)
        self._held_cost = self._fixed_cost = self._slot_cost = self._metadata_cost = 0
        self._readers = []  # 每文件一个读取器；读到EOF并关闭后置None。
        self._facts = []  # 每文件已关闭读取器的(count, decode_calls, first_ns, last_ns)。
        self.file_facts = []  # 每文件读完后的(帧数, 最早, 最晚)，见CANTextDecodeRead._file_fact；没读完时为None。
        self._heap = []
        self._metadata = None
        self._started = self._primed = self._closed = self._exhausted = False
        self._sequence = 0
        self._last_time = None
        self.retained_count = 0
        # 按块读取（PERF-ROUND3-01/G6）：各文件的列块流归并成的生成器，以及归并中暂存的行按字节预留的费用。
        self._merged = None
        self._hold_cost = 0
        try:
            declarations = _metadata_bytes((tuple(str(item.path) for item in spec.inputs), signals, self._options))
            _reserve_owned_ram(self, 1048576 + 32 * declarations, '_fixed_cost')
        except BaseException as error:
            _cleanup_owner(self, error, 'text_can_cleanup_owner', 'single-process CAN merge setup')
            raise

    @property
    def closed(self):
        """返回实际关闭事实。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    @property
    def exhausted(self):
        """返回全部文件读完的事实。参数: 无。返回: bool。异常: 无。"""
        return self._exhausted

    @property
    def worker_process_count(self):
        """返回实际启动的读取工作进程数；本类在当前进程读取，恒为0。参数: 无。返回: int。异常: 无。"""
        return 0

    @property
    def metadata(self):
        """返回同次DBC元数据。参数: 无。返回: 冻结映射。异常: 未开始时SourceReadError。"""
        if self._metadata is None:
            raise SourceReadError('Single-process CAN merging has not set up the metadata')
        return self._metadata

    def _file_facts(self):
        """列出每个文件当前的(帧数, 解码次数, 最早, 最晚)。参数: 无。返回: list。异常: 无。"""
        return [fact if reader is None else (reader.count, reader.decode_calls, reader.first_ns, reader.last_ns)
                for reader, fact in zip(self._readers, self._facts)]

    @property
    def count(self):
        """返回已读原始帧总数。参数: 无。返回: int。异常: 无。"""
        return sum(item[0] for item in self._file_facts())

    @property
    def decode_calls(self):
        """返回已发生的DBC解码次数。参数: 无。返回: int。异常: 无。"""
        return sum(item[1] for item in self._file_facts())

    @property
    def first_ns(self):
        """返回已读帧的最早分析纳秒。参数: 无。返回: int或None。异常: 无。"""
        values = [item[2] for item in self._file_facts() if item[2] is not None]
        return min(values) if values else None

    @property
    def last_ns(self):
        """返回已读帧的最晚分析纳秒。参数: 无。返回: int或None。异常: 无。"""
        values = [item[3] for item in self._file_facts() if item[3] is not None]
        return max(values) if values else None

    def _wrapped(self, index: int, error: Exception) -> SourceReadError:
        """按工作进程原有格式包装单个文件的读取错误。

        参数:
            index (int): 出错文件在列表中的位置。
            error (Exception): 读取器抛出的原错误。
        返回: SourceReadError。与工作进程路径相同，只带“路径: 类型: 原因”一层文字，
            不再挂原错误作为原因，报错链与原暂存归并逐字相同。异常: 无。
        """
        return SourceReadError(f'{self.spec.inputs[index].path}: {type(error).__name__}: {error}')

    def prepare_metadata(self):
        """按文件顺序打开全部读取器并取得同次DBC元数据，不读取报文。

        参数: 无。返回: 冻结元数据。
        异常: 打开、DBC或元数据不一致SourceReadError；预算错误原样；清理由本对象负责。
        """
        if self._closed:
            raise SourceReadError('Single-process CAN merging is closed')
        if self._started:
            return self.metadata
        from ..sources.text_can_decode import CANTextDecodeRead
        try:
            # 堆中每个文件至多一条尚未交出的记录；按工作进程接受的单条记录上限一次预付。
            _reserve_owned_ram(self, len(self.spec.inputs) * RECORD_RAM_LIMIT, '_slot_cost')
            for index, item in enumerate(self.spec.inputs):
                single = replace(self.spec, inputs=(item,), file_merge='concatenate')
                try:
                    borrowed = {} if self._context is None else {'database_context': self._context}
                    reader = CANTextDecodeRead(single, self._budget, self.signals, **self._options, **borrowed)
                except BudgetExceededError:
                    raise
                except Exception as error:
                    owner = getattr(error, 'text_can_cleanup_owner', None)
                    if owner is not None:
                        owner.close()
                    raise self._wrapped(index, error) from None
                self._readers.append(reader)
                self._facts.append(None)
                self.file_facts.append(None)
                try:
                    # 与工作进程相同：元数据先转为可传输结构、编码再还原，保证冻结结果一致。
                    frozen = freeze_metadata(decode_metadata(encode_metadata(plain(reader.prepare_metadata()))))
                except BudgetExceededError:
                    raise
                except Exception as error:
                    raise self._wrapped(index, error) from None
                if self._metadata is None:
                    _reserve_owned_ram(self, 65536 + 32 * _metadata_bytes(frozen), '_metadata_cost')
                    self._metadata = frozen
                elif frozen != self._metadata:
                    raise SourceReadError('The parallel files use different DBC metadata')
            self._started = True
            return self._metadata
        except BaseException as error:
            _cleanup_owner(self, error, 'text_can_cleanup_owner', 'single-process CAN merge start')
            raise

    def _push(self, index: int) -> None:
        """为一个文件取下一条记录放入堆；文件EOF时保留其事实并关闭读取器。

        参数:
            index (int): 文件在列表中的位置。
        返回: None。异常: 读取错误按工作进程格式包装；预算错误原样。
        """
        reader = self._readers[index]
        if reader is None:
            return
        try:
            record = next(reader)
        except StopIteration:
            self._facts[index] = (reader.count, reader.decode_calls, reader.first_ns, reader.last_ns)
            self.file_facts[index] = reader.file_facts[0]
            try:
                reader.close()
            except BudgetExceededError:
                raise
            except Exception as error:
                raise self._wrapped(index, error) from None
            self._readers[index] = None
            return
        except BudgetExceededError:
            raise
        except Exception as error:
            raise self._wrapped(index, error) from None
        heapq.heappush(self._heap, (record.raw.time_ns, index, record.raw.sequence, record))

    def _file_chunks(self, index: int):
        """一个文件的列块流：能整块解码时直接取列块，否则逐条收成列块；文件读完时保留其事实并关闭读取器。

        参数:
            index (int): 文件在列表中的位置。
        返回: 生成器，按文件内顺序交出CANColumnChunk（序号列为文件内的帧序号）。
        异常: 读取错误按工作进程格式包装；预算错误原样。
        """
        from .can_columns import ChunkBuilder
        reader = self._readers[index]
        while True:
            try:
                chunk = reader.block_columns(True)
                eof = False
                if chunk is None:
                    builder = ChunkBuilder(raw_sequence=True)
                    while not builder.full:
                        try:
                            builder.add(next(reader))
                        except StopIteration:
                            eof = True
                            break
                        if reader.block_boundary:
                            break
                    chunk = builder.finish()
                if eof:
                    self._facts[index] = (reader.count, reader.decode_calls, reader.first_ns, reader.last_ns)
                    self.file_facts[index] = reader.file_facts[0]
                    reader.close()
                    self._readers[index] = None
            except BudgetExceededError:
                raise
            except Exception as error:
                raise self._wrapped(index, error) from None
            if len(chunk):
                yield chunk
            if eof:
                return

    def _hold(self, held: int) -> None:
        """归并中暂存的行所占字节超过已预留的部分时补预留。参数: held为当前暂存字节数。返回: None。异常: 预算错误。"""
        missing = held - self._slot_cost - self._hold_cost
        if missing > 0:
            _reserve_owned_ram(self, missing, '_hold_cost')

    def next_columns(self):
        """按块读取：交出按“时间、文件位置、文件内序号”归并好的下一个列块（PERF-ROUND3-01/G6）。

        参数: 无。
        返回: CANColumnChunk（至少一行），序号列为全来源归并后的连续序号；全部文件读完返回None。
        异常: 读取、预算错误由本对象登记清理后抛出。
        各文件各出一条列块流（能整块解码就整块，否则逐条收集），由merge_time_order归并；输出的行及其先后
        与__next__逐条出堆相同。同一个对象上按块读取与逐条读取不混用。
        """
        if self._closed or self._exhausted:
            return None
        try:
            if self._merged is None:
                self.prepare_metadata()
                from .can_columns import merge_time_order
                # MF4一段有几兆字节：归并走到哪个文件才打开哪个，内存只随同时交叠的文件数增加。
                floors = first_times(self.spec.inputs) if all(type(item) is MDFSpec for item in self.spec.inputs) else None
                self._merged = merge_time_order([self._file_chunks(index) for index in range(len(self._readers))], hold=self._hold, floors=floors)
            chunk = next(self._merged, None)
            if chunk is None:
                self._exhausted = True
                return None
            from .can_columns import CANColumnChunk
            import numpy as np
            first, last = int(chunk.times[0]), int(chunk.times[-1])
            if self._last_time is not None and first < self._last_time:
                raise SourceReadError('The merged CAN output time goes backwards')
            self._last_time = last
            count = len(chunk)
            sequences = np.arange(self._sequence, self._sequence + count, dtype=np.int64)
            self._sequence += count
            self.retained_count += count
            return CANColumnChunk(chunk.times, chunk.missing, sequences, chunk.layouts, chunk.rows, chunk.columns)
        except BaseException as error:
            _cleanup_owner(self, error, 'text_can_cleanup_owner', 'single-process CAN merge read')
            raise

    def __iter__(self):
        """返回本次游标。参数: 无。返回: self。异常: 无。"""
        return self

    def __next__(self):
        """返回按时间、文件位置、文件内序号归并的下一条记录。

        参数: 无。返回: DecodedCANRecord，带全来源归并后的文件位置和序号。
        异常: StopIteration为全部文件读完；读取、预算错误由本对象登记清理后抛出。
        """
        if self._closed or self._exhausted:
            raise StopIteration
        try:
            self.prepare_metadata()
            if not self._primed:
                # 各文件先读到首条交付记录，最早时间因此已是全来源最早时间。
                for index in range(len(self._readers)):
                    self._push(index)
                self._primed = True
            if not self._heap:
                self._exhausted = True
                raise StopIteration
            _, index, _, record = heapq.heappop(self._heap)
            result = _with_position(record, index, self._sequence)
            self._sequence += 1
            self._push(index)
            if result.raw.time_ns is not None and self._last_time is not None and result.raw.time_ns < self._last_time:
                raise SourceReadError('The merged CAN output time goes backwards')
            self._last_time = result.raw.time_ns
            self.retained_count += 1
            return result
        except StopIteration:
            raise
        except BaseException as error:
            _cleanup_owner(self, error, 'text_can_cleanup_owner', 'single-process CAN merge read')
            raise

    def close(self):
        """关闭全部读取器并释放自有费用；关闭失败保留读取器供重试。

        参数: 无。返回: None。异常: 读取器关闭或预算退款的原错误。
        """
        if self._closed:
            return
        self._heap.clear()
        for index, reader in enumerate(self._readers):
            if reader is not None:
                reader.close()
                self._readers[index] = None
        self._context = None  # 借用的DBC对象由出借方关闭。
        self._metadata = None
        _release_owned_ram(self, self._metadata_cost, '_metadata_cost')
        self._merged = None
        _release_owned_ram(self, self._hold_cost, '_hold_cost')
        _release_owned_ram(self, self._slot_cost, '_slot_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
