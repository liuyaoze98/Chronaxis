"""用报文 ID、所需信号和实际帧类型选择 DBC 定义。

本模块只使用调用方已加载的数据库，不打开 DBC 或日志。候选表仅覆盖当前
请求字段；每次运行保存有限的已见身份，避免省略帧型时混合两种同 ID 报文。
位段字段（BIT-SIGNAL-01，signal为sources.bit_fields的规范文字）不查DBC：解析器按文字还原位段参数，
各自持有一条单信号解码定义；哪一帧带它只看通道、报文ID与帧型，取位用与DBC信号相同的解码函数。
"""

from ..sources.bit_fields import BitField, is_bit_field


def field_matches(field, frame):
    """检查声明是否接受当前实际帧。参数: field定位、frame原帧。返回: bool。异常: 属性错误。
    """
    # 只把未填写的类型当作开放条件；False是明确的标准帧或经典CAN约束。
    return (field.channel == frame.channel and field.frame_id == frame.arbitration_id
            and (field.is_extended is None or field.is_extended == frame.is_extended_id)
            and (field.is_fd is None or field.is_fd == frame.is_fd))


def dbc_candidates(db, frame_id, signal_names=(), is_extended=None, is_fd=None):
    """筛出定义候选，保留同 ID 不同帧型，不采用数据库的最后一项覆盖。

    参数: db为已加载数据库；frame_id整数；signal_names所需名称；两个帧型可省略。
    返回: 候选消息tuple。异常: ValueError为报文或信号不存在；不读取日志。
    """
    # 同数值ID可以同时有标准帧和扩展帧定义，不能使用只保留其中一项的ID字典。
    messages = tuple(message for message in db.messages if message.frame_id == frame_id)
    if not messages:
        raise ValueError('Frame ID not in the DBC: ' + str(frame_id))
    # 先区分缺失信号，避免把错误名称误报为缺少帧型。
    named = tuple(message for message in messages
                  if all(sum(signal.name == name for signal in message.signals) == 1
                         for name in signal_names))
    if not named:
        raise ValueError('The DBC message has no single matching signal: ' + ', '.join(signal_names))
    # 保留用户批准的单向兼容：DBC标为FD、实际选择经典CAN；反方向不放宽。
    selected = tuple(message for message in named
                     if (is_extended is None or message.is_extended_frame == is_extended)
                     and (is_fd is None or message.is_fd == is_fd
                          or message.is_fd is True and is_fd is False))
    if not selected:
        raise ValueError('The DBC message does not match the given standard/extended or CAN/FD type: ' + str(frame_id))
    # 同一帧型仍有两份定义时，之后读取实际帧也无法消除歧义，须现在拒绝。
    kinds = [(message.is_extended_frame, message.is_fd) for message in selected]
    if len(set(kinds)) != len(kinds):
        raise ValueError('The DBC message is still not unique with the same ID, signal and frame type; fix the DBC')
    return selected


def select_message(candidates, frame):
    """按实际类型选唯一定义，允许已批准的 DBC FD 与实际经典 CAN 差异。

    参数: candidates消息tuple、frame实际帧。返回: 唯一消息或None表示不匹配。
    异常: ValueError为实际类型仍不能消除多定义歧义。
    """
    # 按文件中真实帧型筛选，不用载荷长度或ID大小推测类型。
    typed = tuple(message for message in candidates
                  if message.is_extended_frame == frame.is_extended_id
                  and (message.is_fd == frame.is_fd or message.is_fd and not frame.is_fd))
    # 同型定义优先，只有没有同型定义时才使用已批准的单向兼容。
    exact = tuple(message for message in typed if message.is_fd == frame.is_fd)
    selected = exact or typed
    if len(selected) > 1:
        raise ValueError('The DBC still has several definitions with the same ID and frame type; fix the DBC or the signal binding')
    return selected[0] if selected else None


class FrameBindingResolver:
    """持有本次所需定义及已见身份；不保存报文载荷或无关信号。
    """

    def __init__(self, db, fields):
        """建立有限候选表。参数: db已有DBC（来源没有DBC时为None，此时fields只能是位段字段）、fields字段tuple。
        返回: None。异常: 定位错误；没有DBC却有DBC信号字段时为ValueError。
        """
        # 候选与缓存只属于本次读取；按ID缩小逐帧工作范围，不保存原帧内容。
        self.by_id = {}
        self.database = db
        self.candidates = {}
        self.seen = {}
        self.resolved = {}
        # 位段字段 → (位段参数, 单信号解码定义)。没有位段字段时为空，逐帧路径据此不进入位段分支。
        self.bits = {}
        for field in dict.fromkeys(fields):
            if is_bit_field(field.signal):
                bit_field = BitField.parse(field.signal)
                self.bits[field] = (bit_field, bit_field.decoder())
                self.candidates[field] = ()
            else:
                if db is None:
                    raise ValueError('The source has no DBC, so this DBC signal cannot be found: ' + field.signal)
                self.candidates[field] = dbc_candidates(db, field.frame_id, (field.signal,),
                                                        field.is_extended, field.is_fd)
            self.by_id.setdefault(field.frame_id, []).append(field)

    def fields_for(self, frame):
        """取得真实匹配字段，并拒绝后续帧改变同一省略型绑定的身份。

        参数: frame实际数据帧。返回: 匹配字段tuple。异常: ValueError为运行中出现歧义。
        """
        # 远程帧和错误帧没有普通信号更新；成功匹配的身份可在后续同型帧复用。
        if frame.is_remote_frame or frame.is_error_frame:
            return ()
        key = (frame.channel, frame.arbitration_id, frame.is_extended_id, frame.is_fd)
        if key in self.resolved:
            return self.resolved[key][0]
        # 对每个实际包含目标信号的候选检查身份；无关类型不清掉原信号的有效值。
        result = []
        for field in self.by_id.get(frame.arbitration_id, ()):
            # 位段字段没有DBC候选要核：通道、报文ID与帧型相符就属于这一帧（是否真的带值在解码时看only_if与帧长）。
            if not field_matches(field, frame) or (field not in self.bits
                                                   and select_message(self.candidates[field], frame) is None):
                continue
            identity = (frame.is_extended_id, frame.is_fd)
            previous = self.seen.get(field)
            if previous is not None and previous != identity:
                missing = 'is_extended' if previous[0] != identity[0] else 'is_fd'
                raise ValueError('One binding matches several frame types; add ' + missing + ': ' + field.signal)
            self.seen[field] = identity
            result.append(field)
        # 只缓存匹配到已声明字段的帧，避免无关ID使缓存随日志规模增长。
        fields = tuple(result)
        if fields:
            self.resolved[key] = (fields, self.message_for(frame, fields))
        return fields

    def message_for(self, frame, fields):
        """核同一帧的字段来自同一解码定义。参数: frame原帧、fields匹配字段。返回: 消息或None。异常: 歧义。
        """
        # 同一帧的多个目标信号必须共用同一DBC消息对象，不能拼接不同定义的结果。
        key = (frame.channel, frame.arbitration_id, frame.is_extended_id, frame.is_fd)
        if key in self.resolved:
            return self.resolved[key][1]
        messages = []
        for field in fields:
            # 位段字段各有自己的解码定义，不参与“同一帧共用一条DBC定义”的核对。
            if field in self.bits:
                continue
            message = select_message(self.candidates[field], frame)
            if message is not None and all(message is not other for other in messages):
                messages.append(message)
        if len(messages) > 1:
            raise ValueError('Signals of one frame point to several DBC definitions, so it cannot be decoded')
        return messages[0] if messages else None

    def bit_values(self, frame: 'LegacyRawFrame', fields: tuple, short: dict) -> list:
        """解出这一帧实际带有的位段字段（BIT-SIGNAL-01）。

        参数: frame为实际数据帧；fields为fields_for给出的本帧字段（其中的DBC字段被跳过）；
            short为调用方持有的计数表{字段: 帧数}，帧比位段所需字节短时在这里加1。
        返回: [(字段, 解码值), ...]，只含这一帧带有的位段字段，顺序同fields。
        异常: cantools解码错误原样传出。
        规则: 先看only_if——指定字节不都等于给定值的帧不带这个信号，不计数、不交付；
            再看帧长——数据比位段所需的字节短时同样不交付，并计入short（运行结束时告诉用户）。
            两种情况都不产生更新，信号的前值保留到有效期结束。
        """
        data = frame.data
        result = []
        for field in fields:
            entry = self.bits.get(field)
            if entry is None:
                continue
            bit_field, decoder = entry
            if not bit_field.matches(data):
                continue
            if len(data) < bit_field.needed_bytes:
                short[field] = short.get(field, 0) + 1
                continue
            # 与DBC信号相同的调用与参数；结果字典以位段的规范文字（即field.signal）为键。
            result.append((field, decoder.decode(data, decode_choices=False, allow_truncated=True)[field.signal]))
        return result

    def missing_flags(self, channel, frame_id, extended, fd):
        """为缺少帧型列的原始CSV寻找唯一声明，绝不按小ID或短载荷猜经典帧。

        参数: channel/frame_id为已解析身份；extended/fd为实际列值或None。
        返回: 两个已确定bool。异常: ValueError提示缺失的源列或绑定帧型。
        """
        # 已绑定字段先提供候选；DBC为FD时不能据此猜实际CSV一定是FD。
        choices = set()
        fields = tuple(field for field in self.by_id.get(frame_id, ()) if field.channel == channel)
        for field in fields:
            for message in self.candidates[field]:
                for candidate_fd in ((field.is_fd,) if field.is_fd is not None
                                     else (False, True) if message.is_fd else (False,)):
                    choices.add((message.is_extended_frame, candidate_fd))
        if not fields:
            # 导出未绑定的原帧仍需完整身份，不能替无关帧伪造标准/经典标记。
            # 没有DBC（FRAME-CONVERT-01）时无从补帧型，交给下面的报错提示补列。
            for message in (() if self.database is None else self.database.messages):
                if message.frame_id == frame_id:
                    for candidate_fd in ((False, True) if message.is_fd else (False,)):
                        choices.add((message.is_extended_frame, candidate_fd))
        # 有列值时以实际列值收窄；只有唯一剩余组合才能补齐缺列。
        choices = {pair for pair in choices if (extended is None or pair[0] == extended)
                   and (fd is None or pair[1] == fd)}
        if len(choices) != 1:
            missing = 'is_extended_id / is_extended' if extended is None and len({p[0] for p in choices}) != 1 else 'is_fd'
            raise ValueError('The CSV frame type cannot be told; add a column mapping or binding setting ' + missing)
        return next(iter(choices))
