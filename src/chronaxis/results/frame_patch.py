"""用已有DBC位域工具更新明确的连续信号，其他位沿用同一基础帧。

调用者传入本次已加载的cantools Message及本次已解码的物理值，不再次读取DBC
或解码原帧。整数按nearest_even-v1量化，浮点沿DBC编码后核实际表示误差。
码值或物理值越界立即拒绝。只更新选中位的掩码，计数、校验及未知位保持；
这些生成帧不承诺校验码有效或可用于车辆回放。
连续量可以带取值表（FIX-EXPORT-02，BUG-RESAMPLE-001）：取值表只含无效类文字（Invalid、Reserved等）与数字范围说明时，
信号仍是数值信号；取值表里有状态名的才拒绝。无效码按分析侧同一口径识别：invalid()判断一个已解码的值是否落在无效码上，
patch()在量化结果落在无效码上时抛InvalidCodeResult，调用方据此不生成该帧。
"""

from dataclasses import dataclass, replace
from fractions import Fraction
from math import isfinite

from .budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..legacy.decode_policy import stated_payload_length
from ..legacy.records import normalize_frame_id


class InvalidCodeResult(ValueError):
    """插值结果量化后落在DBC取值表标为无效的原始码上；调用方应把这个网格点记为未生成，而不是写出一帧无效值。"""


@dataclass(frozen=True)
class FrameRebuildRule:
    """明确报文身份、连续字段及禁止插值的字段；声明不能从名字猜业务含义。"""

    channel: int
    frame_id: int
    continuous: tuple[str,...]
    is_extended: bool | None = None  # 省略时按实际帧与DBC确定，不等同标准帧。
    is_fd: bool | None = None  # 省略时保留输入帧的实际CAN/FD类型。
    protected: tuple[str,...] = ()
    same_time_policy: str = 'error'

    def __post_init__(self):
        """核身份和字段分类。参数: 无。返回: None。异常: 非法/重复/保护字段冲突。
        """
        # ID只在规则建立时归一化，避免每个输出帧重新解释进制。
        object.__setattr__(self,'frame_id',normalize_frame_id(self.frame_id))
        if (type(self.channel) is not int or self.channel<0
                or self.is_extended is False and self.frame_id>0x7ff
                or self.is_extended is not None and type(self.is_extended) is not bool
                or self.is_fd is not None and type(self.is_fd) is not bool
                or self.same_time_policy not in ('error','last_by_sequence')):
            raise ValueError('Invalid frame rebuild identity or same-time policy')
        for names in (self.continuous,self.protected):
            if type(names) is not tuple or len(names)>4096 or any(type(n) is not str or not n for n in names) or len(set(names))!=len(names):
                raise ValueError('Frame rebuild fields must be a tuple of unique non-empty names')
        if not self.continuous or set(self.continuous)&set(self.protected):
            raise ValueError('Choose continuous signals; protected counter or checksum fields cannot be interpolated')

    def matches(self,frame):
        """按实际帧身份匹配。参数: frame原帧。返回: bool。异常: 原模型访问错。
        """
        return (frame.channel==self.channel and frame.arbitration_id==self.frame_id
            and (self.is_extended is None or frame.is_extended_id==self.is_extended)
            and (self.is_fd is None or frame.is_fd==self.is_fd))


class DBCFramePatch:
    """借用一条已加载DBC定义，拥有选中位格式与预算；只缓存当前复用布局。"""

    def __init__(self,rule,message,budget):
        """核DBC身份与连续字段并预约格式空间。参数: rule/message/budget。返回: patcher。异常: 不匹配或预算错。
        """
        if type(rule) is not FrameRebuildRule:
            raise TypeError('needs a FrameRebuildRule')
        self.rule=rule; self.message=message; self._budget=budget
        self._held_cost=self._fixed_cost=0; self._closed=False
        self.signals={}; self.formats=None; self.active=(); self.mask=0
        self._identity=None
        self._invalid_codes={}; self._invalid_values={}  # 连续量名 → 无效原始码区间、无效解码值闭区间；没有无效码的信号不在其中。
        try:
            _reserve_owned_ram(self,262144+len(message.signals)*16384,'_fixed_cost')
            if (message.frame_id!=rule.frame_id
                    or rule.is_extended is not None and message.is_extended_frame!=rule.is_extended
                    or rule.is_fd is True and not message.is_fd
                    or not 0<message.length<=64 or message.is_container):
                raise ValueError('The rebuild rule does not match the DBC message ID or payload, or the message is a container message')
            self.signals={signal.name:signal for signal in message.signals}
            for name in (*rule.continuous,*rule.protected):
                if name not in self.signals:
                    raise ValueError('The DBC is missing rebuild fields: '+name)
            for name in rule.continuous:
                signal=self.signals[name]
                if signal.is_multiplexer or not signal.scale or signal.length==1 or signal.choices and signal.is_float:
                    raise ValueError('A multiplexer selector, an enum or bool signal, or a signal with scale 0 cannot be used as a continuous signal: '+name)
                if signal.choices:
                    # 取值表只给数值加说明（无效码、数字范围）时仍是数值信号；有状态名的是枚举，不能插值。
                    from ..planning.dbc_defaults import numeric_table_facts
                    states,codes,values=numeric_table_facts(signal)
                    if states:
                        raise ValueError('A multiplexer selector, an enum or bool signal, or a signal with scale 0 cannot be used as a continuous signal: '+name+' (its value table has state names: '
                            +', '.join(states[:5])+(' and more' if len(states)>5 else '')+'; a numeric signal whose value table only has invalid codes and range notes is fine)')
                    if codes:
                        self._invalid_codes[name]=tuple(codes); self._invalid_values[name]=tuple(values)
        except BaseException as error:
            _cleanup_owner(self,error,'frame_patch_cleanup_owner','DBC bit field rebuild setup')
            raise

    def accept_frame(self,frame):
        """检查实际基础帧与选定DBC，并识别自动规则后续出现的帧型冲突。

        参数: frame为同次输入原帧。返回: None。异常: ValueError为类型不匹配或歧义。
        副作用: 只记录首次匹配的两个类型标志，后续同型帧不扩大状态。
        """
        if (not self.rule.matches(frame) or frame.is_extended_id!=self.message.is_extended_frame
                or frame.is_fd and not self.message.is_fd):
            raise ValueError('The rebuilt frame does not match the chosen DBC frame type')
        identity=(frame.is_extended_id,frame.is_fd)
        if self._identity is not None and self._identity!=identity:
            flag='is_extended' if self._identity[0]!=identity[0] else 'is_fd'
            raise ValueError('The rebuild rule matches several frame types; add more detail'+flag)
        self._identity=identity

    def invalid(self,name: str,value: 'int | float') -> bool:
        """判断一个连续量的已解码值是否落在DBC取值表标为无效的码上。

        参数: name为连续量名；value为同次解码得到的有限数值（未套用取值表）。返回: bool。异常: 无。
        判断方法与分析侧相同：无效原始码区间换算成解码值闭区间，值落在其中即无效。
        """
        for low,high in self._invalid_values.get(name,()):
            if low<=value<=high:
                return True
        return False

    def selected(self,layout):
        """只取当前复用分支适用的连续字段。参数: layout原生选择器码值tuple。返回: 名称tuple。异常: 布局非法。
        """
        selectors=dict(layout)
        if len(selectors)!=len(layout) or any(name not in self.signals or not self.signals[name].is_multiplexer
                or type(value) is not int for name,value in layout):
            raise ValueError('Invalid message multiplexing layout')
        selected=[]
        for name in self.rule.continuous:
            signal=self.signals[name]; visited=set(); applicable=True
            # 沿真实父选择器判断，避免将另一分支同位置的位当作本连续量。
            while signal.multiplexer_signal is not None:
                parent=signal.multiplexer_signal
                if parent in visited or parent not in self.signals:
                    raise ValueError('Invalid DBC multiplexer parent chain')
                visited.add(parent)
                if parent not in selectors or selectors[parent] not in signal.multiplexer_ids:
                    applicable=False; break
                signal=self.signals[parent]
            if applicable:
                selected.append(name)
        return tuple(selected)

    def patch(self,base,values,layout,*,exact_values=None,trace=True):
        """仅按允许掩码更新载荷并记录量化误差。

        参数: base同一基础LegacyRawFrame；values所需物理估计dict；layout实际复用布局；
            exact_values可选的有理数编码目标，用于避免中间float改变半码决策。
        返回: (新帧, 每字段目标/码值/实际值/误差tuple)。异常: 缺值、范围/格式/编码错误；
            InvalidCodeResult为某个连续量量化后的码落在取值表标为无效的码上。
        """
        # DLC按所表示的字节数比较：经典帧DLC 9–15表示8字节（BUG-ASC-003）。
        if self._closed or not self.rule.matches(base) or stated_payload_length(base)!=self.message.length or len(base.data)!=self.message.length:
            raise ValueError('The base frame for the rebuild is closed, or its ID or length does not match')
        self.accept_frame(base)
        selected=self.selected(layout)
        if not selected or set(values)!=set(selected):
            raise ValueError('The current multiplexing layout is missing a required continuous value')
        if exact_values is not None and (set(exact_values)!=set(selected) or any(type(v) is not Fraction for v in exact_values.values())):
            raise ValueError('An exact quantization target needs Fraction fields in the same group')
        from cantools.database.utils import create_encode_decode_formats,encode_data,decode_data
        if selected!=self.active:
            # 编解码格式来自现有库；仅所选信号的非padding位允许改变。
            self.formats=create_encode_decode_formats([self.signals[n] for n in selected],self.message.length)
            self.mask=((1<<(self.message.length*8))-1)^self.formats.padding_mask
            self.active=selected
        raw={}
        for name in selected:
            signal=self.signals[name]; value=values[name]
            if type(value) not in (int,float) or not isfinite(value):
                raise ValueError('A rebuilt physical value must be finite: '+name)
            physical=Fraction(str(value)) if exact_values is None else exact_values[name]
            scale=Fraction(str(signal.scale)); offset=Fraction(str(signal.offset))
            if ((signal.minimum is not None and physical<Fraction(str(signal.minimum)))
                    or (signal.maximum is not None and physical>Fraction(str(signal.maximum)))):
                raise ValueError('A rebuilt target physical value is out of range: '+name)
            code=(physical-offset)/scale
            if signal.is_float:
                raw[name]=float(code)
            else:
                # Fraction的round精确实现最近整数/恰半取偶，负倍率和负值同样适用。
                integer=round(code)
                low=-(1<<(signal.length-1)) if signal.is_signed else 0
                high=(1<<(signal.length-int(signal.is_signed)))-1
                if not low<=integer<=high:
                    raise ValueError('A rebuilt raw value does not fit the bit width: '+name)
                if any(first<=integer<=last for first,last in self._invalid_codes.get(name,())):
                    raise InvalidCodeResult('A rebuilt raw value is a code the DBC marks as invalid: '+name)
                raw[name]=integer
        fields=[self.signals[n] for n in selected]
        encoded=encode_data(raw,fields,self.formats,scaling=False)
        payload=((int.from_bytes(base.data,'big')&~self.mask)|(encoded&self.mask)).to_bytes(self.message.length,'big')
        decoded=decode_data(payload,self.message.length,fields,self.formats,False,True,False,False)
        facts=[]
        for name in selected:
            signal=self.signals[name]; actual=decoded[name]
            if (not isfinite(actual) or signal.minimum is not None and actual<signal.minimum
                    or signal.maximum is not None and actual>signal.maximum):
                raise ValueError('A physical value after quantization is out of range: '+name)
            if trace:
                target=Fraction(str(values[name])) if exact_values is None else exact_values[name]
                facts.append((name,float(target),raw[name],actual,float(Fraction(str(actual))-target)))
        return replace(base,data=payload),tuple(facts)

    def close(self):
        """释放本格式缓存，不关闭借用DBC。参数: 无。返回: None。异常: 费用释放错可重试。
        """
        if self._closed:
            return
        self.signals.clear(); self.formats=None; self.message=None; self.active=()
        self._invalid_codes={}; self._invalid_values={}
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost'); self._closed=True
