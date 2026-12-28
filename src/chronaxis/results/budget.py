"""维护共享资源账本、自有RAM交易槽及未返回owner的有限清理协议。

输入为显式正整数限额及申请bytes，输出为检查后的当前/峰值统计。
RAM申请先校验再分配，释放只能抵销已申请金额；spool保留诊断文件，累计不释放。
可让出的数据（报告里的曲线，HTML-REPORT-01/E2）另记一笔：同样占限额，但分析一要用就整个让出，所以分析能不能做完、
各处按余额做的选择、清单里的资源数，都与没有这笔数据时相同。
AnalysisRunner及执行组件共用账本登记数组nbytes、状态和历史存储费用；它不代表全进程RSS上限。
三个资源事务helper只围绕直接预算调用登记实际归属，或委托真实owner.close，
不创建来源、数组或文件。轻量累计器可复用这些协议，无需加载结果编解码和暂存。
_close_file_handle是各暂存、读取与导出对象共用的文件关闭步骤，使“关闭失败后可再次关闭”
在Python 3.12至3.15上行为一致（PY314-01，BUG-PY-001）。
"""

from typing import IO

# 明确超限异常，首版不降采样、丢结果或偷改窗口。
from .errors import BudgetExceededError

# 配置省略execution.memory_budget_bytes时的新分析层内存预算，1GiB（BUG-PERF-005）。
# 原默认256MiB在4个读取进程、十几项计算的十文件计划上，固定预约本身就接近上限；
# 实测这类计划的估算峰值约270到335MiB，1GiB约留三倍余量。它是估算额度，不是整进程RSS上限。
DEFAULT_MEMORY_BUDGET_BYTES = 1073741824
_MIB = 1048576  # 报错里把字节换算成MiB，便于用户对照配置。


def _reserve_owned_ram(owner, amount: int, slot: str) -> None:
    """预约一笔RAM并按实际账本登记owner及指定槽位，覆盖成功后取消。

    参数: owner已初始化_budget/_held_cost/slot；amount为bytes；slot为实际费用字段。
    返回: None。异常: 原预算/取消传播，未实际入账不增加自有费用。
    边界: 仅围绕一次单线程直接预算调用判断，不用子操作后的总额猜测借用费用。
    """
    # 预算回调可能先更新再抛异常，finally必须登记已成功的这一笔申请。
    before = owner._budget.ram_bytes
    try:
        owner._budget.reserve_ram(amount)
    finally:
        if owner._budget.ram_bytes == before + amount:
            owner._held_cost += amount
            setattr(owner, slot, getattr(owner, slot) + amount)


def _release_owned_ram(owner, amount: int, slot: str) -> None:
    """抵销一笔实际自有RAM，释放前取消保留金额，释放后取消立即清账。

    参数: owner持有实际_budget/_held_cost/slot；amount为bytes；slot为对应实际费用。
    返回: None。异常: 原预算/取消传播，恢复后不得重复抵销已释放金额。
    """
    # 空槽不调用外部预算回调，也不把未付金额用于抵销其他owner的费用。
    if amount == 0:
        return
    before = owner._budget.ram_bytes
    try:
        owner._budget.release_ram(amount)
    finally:
        if owner._budget.ram_bytes == before - amount:
            owner._held_cost -= amount
            setattr(owner, slot, getattr(owner, slot) - amount)


def _cleanup_owner(owner, exc: BaseException, attribute: str, label: str) -> None:
    """尝试关闭构造未返回的真实owner，持续失败将恢复句柄附在原异常。

    参数: owner为实际部分构造对象；exc为原异常；attribute为恢复属性名；label为说明。
    返回: None，不覆盖原异常。异常: 关闭错误记录在原异常notes中，不向外替换它。
    """
    # 至多两次处理瞬时关闭取消；持续故障保留原对象，调用方恢复后显式close。
    for attempt in range(2):
        try:
            owner.close()
            break
        except BaseException as cleanup:
            exc.add_note(f'{label} cleanup failed (attempt {attempt + 1}): {type(cleanup).__name__}')
    if not (getattr(owner, '_closed', False) or getattr(owner, 'closed', False)):
        setattr(exc, attribute, owner)
        exc.add_note(f'After freeing resources, call {attribute}.close()')


def _close_file_handle(handle: IO) -> None:
    """关闭一个文件对象；带缓冲的文件关完后底层文件仍开着时，直接关闭底层文件。

    参数: handle为调用方持有的文件对象，可以是带缓冲的二进制文件、文本读取文件、临时文件包装或无缓冲FileIO。
    返回: None。
    异常: 原close错误或取消（如KeyboardInterrupt）原样传播；句柄仍由调用方持有，可再次调用本函数重试。
    边界: Python 3.14起，带缓冲的文件在底层文件关闭失败后，再调用close直接返回、不报错，也不再关闭底层文件
        （3.12、3.13会重新关闭）；临时文件包装在各版本第二次close都不再关闭文件。所以先按对象自己的方式关闭，
        关完再看底层文件，仍开着就直接关闭它，失败同样抛出，下次调用还会再关。第一次关闭失败时不在同一次调用里
        补关底层文件，每次调用至多让底层文件关闭一次。已经关好的文件再调用不做任何事。
        文本写入文件在3.14起重试时，文本层先刷新已释放的缓冲而报ValueError，本函数不处理；产品里没有需要重试
        关闭的文本写入文件。
    """
    # 先走对象自己的关闭：带缓冲的文件先写出缓冲里的数据，再关闭底层文件。
    handle.close()
    # 文本文件的底层在buffer.raw，二进制带缓冲文件和临时文件包装在raw；无缓冲FileIO两者都没有，到此结束。
    layer = getattr(handle, 'buffer', handle)
    raw = getattr(layer, 'raw', None)
    # 底层文件仍开着只会出现在此前关闭失败后的重试：直接关闭，失败照样抛出供下次重试。
    if raw is not None and not raw.closed:
        raw.close()


class ResourceBudget:
    """保存限额与单线程共享计数；每次申请失败都保持原计数不变。"""

    # 默认值直接写数字，API参考才能显示1GiB；它与DEFAULT_MEMORY_BUDGET_BYTES相同，由test_budget_default核对。
    def __init__(self, memory_budget_bytes: int = 1073741824, spool_quota_bytes: int | None = None):
        """校验并初始化资源计数，不分配数组或创建文件。

        参数: memory_budget_bytes为RAM估算bytes，省略时1073741824（1GiB），与配置省略时的默认值相同；
            spool_quota_bytes为可选累计限额。
        返回: 新账本。异常: ValueError为bool、非正数或非原生int。
        """
        # 配置从计划传入也重新校验，不能把None磁盘配额解释为无限物理磁盘。
        for value in (memory_budget_bytes, spool_quota_bytes):
            if value is not None and (type(value) is not int or value <= 0):
                raise ValueError('Resource limits must be positive int values')
        if memory_budget_bytes is None:
            raise ValueError('The RAM limit cannot be left out')
        self.memory_budget_bytes = memory_budget_bytes
        self.spool_quota_bytes = spool_quota_bytes
        self.ram_bytes = self.peak_ram_bytes = self.spool_bytes = 0
        # 可让出的数据占的内存与磁盘，不计入上面三项；_spare为它的所有者，没有时为None。
        self.spare_ram_bytes = self.spare_spool_bytes = 0
        self._spare, self._spare_held = None, False

    def attach_spare(self, owner: 'CurveCapture') -> None:
        """登记可让出数据的所有者；额度不够分析用时调用它的give_up。

        参数: owner (CurveCapture): 所有者；give_up(原因)要立即交还它占的全部额度，而且不能报错。
        返回: None。异常: ValueError为已经登记过一个。
        """
        if self._spare is not None:
            raise ValueError('Only one owner of spare data can be registered')
        self._spare = owner

    def hold_spare(self, held: bool) -> None:
        """按行读信号表时，读一行之前先把剩下的内存全占上、读完马上退回多余的；这样的申请前后各调用一次，中间不让出数据。

        参数: held (bool): 占之前写True，退回以后写False；退回以后仍放不下的，这时才让出。
        返回: None。异常: 无。
        """
        self._spare_held = held
        if not held and self.spare_ram_bytes and self.ram_bytes + self.spare_ram_bytes > self.memory_budget_bytes:
            self._spare.give_up('memory')

    def try_spare(self, ram: int = 0, spool: int = 0) -> bool:
        """为可让出的数据申请额度；不够时不报错，也不动账本。

        参数: ram (int): 要占的内存字节数；spool (int): 要写进暂存的字节数。
        返回: bool，False为额度不够。异常: ValueError为非法金额。
        """
        self._amount(ram)
        self._amount(spool)
        if (self.ram_bytes + self.spare_ram_bytes + ram > self.memory_budget_bytes
                or self.spool_quota_bytes is not None
                and self.spool_bytes + self.spare_spool_bytes + spool > self.spool_quota_bytes):
            return False
        self.spare_ram_bytes += ram
        self.spare_spool_bytes += spool
        return True

    def return_spare(self, ram: int = 0, spool: int = 0) -> None:
        """交还可让出数据占的额度；文件已经删掉的暂存也交还。

        参数: ram (int): 交还的内存字节数；spool (int): 交还的暂存字节数。
        返回: None。异常: ValueError为非法金额，或比占着的多。
        """
        self._amount(ram)
        self._amount(spool)
        if ram > self.spare_ram_bytes or spool > self.spare_spool_bytes:
            raise ValueError('Returned more spare memory or disk than was taken')
        self.spare_ram_bytes -= ram
        self.spare_spool_bytes -= spool

    def reserve_ram(self, amount: int) -> None:
        """在分配前保守申请新层RAM，失败不修改账本。可让出的数据挡着时先让它让出。

        参数: amount为非负原生int bytes。返回: None。
        异常: ValueError为金额错误；BudgetExceededError为超限。
        """
        # 使用Python整数避免账本定宽溢出。
        self._amount(amount)
        if self.spare_ram_bytes and not self._spare_held and self.ram_bytes + self.spare_ram_bytes + amount > self.memory_budget_bytes:
            self._spare.give_up('memory')
        if self.ram_bytes + amount > self.memory_budget_bytes:
            # 前半句保留原始字节数供排查；后半句告诉用户改哪个配置项，不自动放宽或丢数据。
            raise BudgetExceededError(
                f'Estimated analysis RAM exceeds the budget: {self.ram_bytes}+{amount}>{self.memory_budget_bytes}. '
                f'The memory budget of {self.memory_budget_bytes / _MIB:.0f} MiB is not enough for this plan; '
                f'write a larger byte count in execution.memory_budget_bytes in the config')
        self.ram_bytes += amount
        self.peak_ram_bytes = max(self.peak_ram_bytes, self.ram_bytes)

    def release_ram(self, amount: int) -> None:
        """释放已有申请，不能凭负数或重复释放隐藏状态开销。

        参数: amount为非负原生int bytes。返回: None。
        异常: ValueError为金额错误或超出当前申请。
        """
        self._amount(amount)
        if amount > self.ram_bytes:
            raise ValueError('Freed more RAM than was reserved')
        self.ram_bytes -= amount

    def reserve_spool(self, amount: int) -> None:
        """写入前累计申请磁盘量，失败或部分写入也保守保留申请。可让出的数据挡着时先让它让出。

        参数: amount为非负原生int bytes。返回: None。
        异常: ValueError为金额错误；BudgetExceededError为累计超配额。
        """
        self._amount(amount)
        quota = self.spool_quota_bytes
        if quota is not None and self.spare_spool_bytes and self.spool_bytes + self.spare_spool_bytes + amount > quota:
            self._spare.give_up('disk')
        if quota is not None and self.spool_bytes + amount > quota:
            raise BudgetExceededError('Temporary files on disk exceed spool_quota_bytes')
        self.spool_bytes += amount

    @staticmethod
    def _amount(amount: int) -> None:
        """检查金额，防止布尔和负数影响预算。

        参数: amount为申请金额。返回: None。异常: ValueError为非法金额。
        """
        if type(amount) is not int or amount < 0:
            raise ValueError('Resource amounts must be non-negative int values')

    def snapshot(self) -> dict:
        """返回独立的小型资源快照，不修改计数。

        参数: 无。返回: 限额、当前/峰值RAM估算和累计spool预留。
        异常: 无；整进程RSS不在此模型内。
        """
        return {'memory_budget_bytes': self.memory_budget_bytes, 'spool_quota_bytes': self.spool_quota_bytes,
                'ram_estimated_bytes': self.ram_bytes, 'peak_ram_estimated_bytes': self.peak_ram_bytes,
                'spool_reserved_bytes': self.spool_bytes, 'whole_process_rss': 'not_measured'}
