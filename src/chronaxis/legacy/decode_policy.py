"""原始报文的长度检查与显式纯BLF串行解码政策。

只对所需数据帧核所选长度规则。串行兼容函数保留唯一ID和多定义ID的既有异常
范围；普通并行和文本入口不自动使用这一兼容规则。返回空值时不继承前值。
stated_payload_length给出DLC所表示的字节数：经典数据帧DLC 9–15按CAN标准为8字节（BUG-ASC-003），
长度检查及按DBC重建报文时的长度比较都用它，不直接拿DLC与字节数比。"""


def validate_decode_policy(value):
    """核验长度政策。参数: value为政策名。返回: 原字符串。异常: ValueError。
    """
    if type(value) is not str or value not in ('legacy', 'strict', 'partial'):
        raise ValueError('decode_policy must be legacy, strict or partial')
    return value


def stated_payload_length(frame: 'can.Message | LegacyRawFrame'):
    """返回帧的DLC所表示的数据字节数，不读载荷。

    参数: frame为原帧（LegacyRawFrame或python-can Message），须有dlc；dlc为9–15时还读is_fd。类型标注只写给生成的参考看，
        运行时不导入can或LegacyRawFrame。
    返回: int；经典数据帧（非CAN FD）的DLC 9–15按CAN标准表示8字节，返回8；其余返回dlc本身
        （CAN FD帧的dlc由各读取器记为实际字节数）。dlc不是整数时原样返回，由调用方按结构错误处理。
    异常: 属性访问错误原样传播。
    边界: BUG-ASC-003。读取时这类帧保留原DLC编码、数据为8字节（BUG-ASC-001），所以长度比较须用本函数，
        不能直接比dlc与字节数。远程帧的DLC只表示请求长度，调用方不对远程帧做这类比较。
    """
    dlc = frame.dlc
    # 只有DLC 9–15需要看帧型：经典帧表示8字节；DLC 0–8与CAN FD帧的字节数就是dlc本身。
    if type(dlc) is int and 9 <= dlc <= 15 and not frame.is_fd:
        return 8
    return dlc


def check_decode_length(frame, expected, policy):
    """解码前检查所需帧长度，不复制载荷或检查无关报文。

    参数: frame为当前原帧；expected为DBC长度；policy已经过静态核验。
    返回: None；partial仅允许载荷短于DBC，不能掩盖DLC与实际字节不一致。
    异常: ValueError表示结构或所选长度政策不符；属性访问错误原样传播。
    边界: DLC与实际字节数按stated_payload_length比较，经典数据帧DLC 9–15带8字节为一致（BUG-ASC-003）；
        DLC 9–15但字节数不是8、DLC超出0–64仍为结构错误。
    """
    if policy == 'legacy':
        return
    size = len(frame.data)
    if (type(frame.dlc) is not int or not 0 <= frame.dlc <= 64 or stated_payload_length(frame) != size
            or (size != expected if policy == 'strict' else size > expected)):
        raise ValueError('The payload length of the chosen DBC message does not match')


def decode_serial_frame(database, frame, message, duplicate_ids):
    """保留纯BLF串行的既有解码政策，不重复检查报文长度或缩放物理值。

    参数: database为本次DBC；frame为当前原消息；message为按实际帧型选择的定义或None；
        duplicate_ids为同ID多定义集合。返回: 解码值字典或失败时的空字典。
    异常: 唯一ID捕获普通Exception；多定义仅捕获DecodeError，其他错误原样传播。
        这一区别只用于明确的串行兼容入口，普通并行和文本入口不自动套用。
    """
    if message is None or frame.arbitration_id not in duplicate_ids:
        try:
            return database.decode_message(frame.arbitration_id, frame.data,
                decode_choices=False, allow_truncated=True)
        except Exception:
            return {}
    from cantools.database.errors import DecodeError
    try:
        return message.decode(frame.data, decode_choices=False, allow_truncated=True)
    except DecodeError:
        return {}
