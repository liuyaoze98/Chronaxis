"""DBC信号的整批取值：对一批报文的数据字节用数组一次取出信号值，逐值与cantools逐帧解码相同（PERF-ROUND3-01/G6）。

要解决的问题: 读取时每条目标报文调用一次cantools解码（拆位、换算、建字典），信号多的计划里这是最大的一段耗时。
    同一种报文各帧的信号位置相同，可以把这些帧的数据字节排成一个(帧数, 字节数)的矩阵，按列一次算出。
输入: cantools加载好的报文定义（Message）与一批数据字节（uint8矩阵）。
输出: 每个信号一列——整数信号是int64数组，带小数系数或偏移的信号是float64数组，类型与cantools给出的Python值一致。
处理步骤:
    1. 按DBC里的起始位、长度、字节序算出信号占哪几个字节、要右移几位、掩码是多少；
    2. 把这几个字节拼成一个64位无符号整数，右移并取掩码得到原始值，有符号信号按补码还原；
    3. 按cantools的换算类别计算物理值：不换算、整数系数与偏移（整数运算）、小数系数或偏移（float64运算，
       运算次序与cantools的`raw * scale + offset`相同）。
不处理的情形（返回None，调用方对这些帧仍逐帧调用cantools）: 多路复用或容器报文、浮点编码的信号、长度超过64位或
    跨9个字节的信号、可能超出int64的值、换算类别不认识的信号。每个信号的计划建好后先用几个样本值与cantools的
    换算函数核对，结果或类型不一致的也按不处理对待。
依赖与副作用: 只依赖numpy与传入的cantools对象；不加载DBC、不读文件、不改传入的对象。
约束: 只在数据长度不小于报文长度的帧上使用（长度不够时cantools会去掉落在数据之外的信号，由调用方逐帧处理）。
"""
import numpy as np

_INT64_MAX = (1 << 63) - 1


class _SignalPlan:
    """一个信号的取值计划：占用的字节、移位、掩码、符号与换算。字段在构造后不变。"""

    __slots__ = ('first', 'count', 'big', 'shift', 'mask', 'length', 'signed', 'kind', 'scale', 'offset')

    def __init__(self, first: int, count: int, big: bool, shift: int, length: int, signed: bool, kind: str, scale: 'int | float',
                 offset: 'int | float') -> None:
        """记下各项。

        参数:
            first: 信号占用的第一个字节在数据里的下标。
            count: 占用的字节数，1到8。
            big: True为大端（摩托罗拉）字节序，False为小端（英特尔）。
            shift: 拼成的整数要右移的位数。
            length: 信号长度（位），1到64。
            signed: 是否有符号。
            kind: 换算类别——'identity'不换算，'integer'整数系数与偏移，'linear'含小数的系数或偏移。
            scale: 系数（int或float）。
            offset: 偏移（int或float）。
        返回: None。异常: 无。
        """
        self.first, self.count, self.big, self.shift, self.length, self.signed = first, count, big, shift, length, signed
        self.mask = np.uint64((1 << length) - 1)
        self.kind, self.scale, self.offset = kind, scale, offset

    def raw(self, payloads: np.ndarray) -> np.ndarray | None:
        """取原始值。

        参数: payloads为uint8矩阵，形状(N, 字节数)，字节数不小于first+count。
        返回: int64数组，形状(N,)；无符号64位信号有值不小于2的63次方时为None（放不进int64）。
        异常: 无。
        """
        word = np.zeros(len(payloads), dtype=np.uint64)
        for position in range(self.count):
            # 大端：前面的字节在高位；小端：前面的字节在低位。
            place = (self.count - 1 - position) if self.big else position
            word |= payloads[:, self.first + position].astype(np.uint64) << np.uint64(8 * place)
        value = (word >> np.uint64(self.shift)) & self.mask
        if self.signed:
            # 补码还原：把信号的最高位顶到第63位，再按有符号数算术右移回来，高位自动填上符号。
            spare = 64 - self.length
            return (value << np.uint64(spare)).view(np.int64) >> np.int64(spare)
        if self.length == 64 and len(value) and int(value.max()) > _INT64_MAX:
            return None
        return value.astype(np.int64)

    def scaled(self, raw: np.ndarray) -> np.ndarray:
        """把原始值换算成物理值，运算次序与cantools的`raw * scale + offset`相同。

        参数: raw为int64数组。
        返回: 'identity'与'integer'为int64数组，'linear'为float64数组。
        异常: 无（整数换算不会溢出，已在建计划时按信号长度核对过）。
        Python里整数乘小数是先把整数换成float再乘，整数加小数是先把整数换成float再加；这里照同样的次序做。
        """
        if self.kind == 'identity':
            return raw
        if self.kind == 'integer':
            return raw * self.scale + self.offset
        product = raw.astype(np.float64) * self.scale if type(self.scale) is float else (raw * self.scale).astype(np.float64)
        return product + float(self.offset)


class MessageColumns:
    """一种DBC报文的整批取值。

    状态: length为报文长度（字节）；regular为这种报文能否整批取值（不是多路复用、不是容器）；
        各信号的计划按名字缓存，None表示这个信号不能整批取值。
    """

    def __init__(self, message: object) -> None:
        """读报文定义。参数: message为cantools的Message。返回: None。异常: 无（读不到预期属性时按不能整批取值处理）。"""
        self.length = message.length
        try:
            self._container = bool(getattr(message, 'is_container', False))  # 容器报文codes()也不取。
        except Exception:  # noqa: BLE001 - 读不到属性时按容器报文对待，交回逐帧解码
            self._container = True
        self._signals = {signal.name: signal for signal in message.signals}
        try:
            self.regular = not message.is_multiplexed() and not getattr(message, 'is_container', False)
        except Exception:  # noqa: BLE001 - 定义异常的报文一律交回逐帧解码
            self.regular = False
        self._plans = {}

    def take(self, payloads: np.ndarray, name: str) -> np.ndarray | None:
        """取一个信号在一批帧上的物理值。

        参数:
            payloads: uint8矩阵，形状(N, 字节数)，字节数不小于报文长度；每行是一帧的数据字节。
            name: 信号名。
        返回: int64或float64数组，形状(N,)，逐值与cantools对每一帧调用`decode(数据, decode_choices=False)`取这个信号相同
            （含整数还是小数的类型）；这个信号不能整批取值时为None。
        异常: 无。
        """
        if not self.regular:
            return None
        if name not in self._plans:
            self._plans[name] = self._plan(self._signals.get(name))
        plan = self._plans[name]
        if plan is None:
            return None
        raw = plan.raw(payloads)
        return None if raw is None else plan.scaled(raw)

    def codes(self, payloads: np.ndarray, name: str) -> np.ndarray | None:
        """取一个信号在一批帧上的原始码（不换算），供解码导出用（CAN-TOOLS-03/B2）。

        参数:
            payloads (np.ndarray): uint8矩阵，形状(N, 字节数)，字节数不小于报文长度；每行是一帧的数据字节；
            name (str): 信号名。
        返回: int64数组，形状(N,)，逐值与cantools对每一帧取这个信号的原始码（scaling=False）相同；这个信号不能整批取值
            （浮点编码、跨9个字节、无符号64位而值放不进int64等，见模块说明）时为None。
        异常: 无。
        与take不同: 多路复用报文也取——哪些帧属于这个信号的分支由调用方判断；容器报文仍不取。take的行为不变。
        """
        if self._container:
            return None
        if name not in self._plans:
            self._plans[name] = self._plan(self._signals.get(name))
        plan = self._plans[name]
        return None if plan is None else plan.raw(payloads)

    def _plan(self, signal: object) -> _SignalPlan | None:
        """为一个信号建取值计划；任何一项不在处理范围内时返回None。

        参数: signal为cantools的Signal，或None（报文里没有这个名字）。
        返回: _SignalPlan或None。
        异常: 无。
        """
        if signal is None:
            return None
        try:
            length, start, conversion = signal.length, signal.start, signal.conversion
            if type(length) is not int or type(start) is not int or not 1 <= length <= 64 or start < 0 or conversion.is_float:
                return None
            if signal.byte_order == 'little_endian':
                first, bit = divmod(start, 8)
                count, shift, big = (bit + length + 7) // 8, bit, False
            elif signal.byte_order == 'big_endian':
                # DBC里大端信号的起始位是最高位，按“字节内从高到低”换成从数据开头数起的位号。
                network = 8 * (start // 8) + (7 - start % 8)
                first, last = network // 8, (network + length - 1) // 8
                count, shift, big = last - first + 1, 8 * (last + 1) - (network + length), True
            else:
                return None
            if count > 8 or first + count > self.length:
                return None
            scale, offset = conversion.scale, conversion.offset
            if type(scale) not in (int, float) or type(offset) not in (int, float):
                return None
            signed = bool(signal.is_signed)
            if scale == 1 and offset == 0 and type(scale) is int and type(offset) is int:
                kind = 'identity'
            elif type(scale) is int and type(offset) is int:
                kind = 'integer'
                # 原始值的绝对值不超过2的length次方：乘系数加偏移后仍须放得进int64。
                if (1 << length) * abs(scale) + abs(offset) > _INT64_MAX:
                    return None
            else:
                kind = 'linear'
                if type(scale) is int and (1 << length) * abs(scale) > _INT64_MAX:
                    return None
            plan = _SignalPlan(first, count, big, shift, length, signed, kind, scale, offset)
            return plan if self._agrees(plan, conversion) else None
        except Exception:  # noqa: BLE001 - 定义里有预料之外的内容时不整批取值
            return None

    @staticmethod
    def _agrees(plan: _SignalPlan, conversion: object) -> bool:
        """用几个样本原始值核对换算与cantools相同（值与类型）。

        参数: plan为刚建好的计划；conversion为这个信号在cantools里的换算对象。
        返回: bool。
        异常: 无（cantools的换算报错时返回False）。
        cantools以后若改了换算类别的划分或运算次序，这里会发现并让这个信号退回逐帧解码。
        """
        if plan.signed:
            low, high = -(1 << (plan.length - 1)), (1 << (plan.length - 1)) - 1
        else:
            low, high = 0, min((1 << plan.length) - 1, _INT64_MAX)
        samples = sorted({low, high, 0, 1, low // 3, high // 3, high // 7, 5, 123} & set(range(low, high + 1)) if high - low < 1000
                         else {low, high, 0, 1, low // 3, high // 3, high // 7, min(5, high), min(123, high)})
        got = plan.scaled(np.array(samples, dtype=np.int64)).tolist()
        try:
            expected = [conversion.raw_to_scaled(value, False) for value in samples]
        except Exception:  # noqa: BLE001
            return False
        return all(type(a) is type(b) and (a == b or a != a and b != b) for a, b in zip(got, expected))
