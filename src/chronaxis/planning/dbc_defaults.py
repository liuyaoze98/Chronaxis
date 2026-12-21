"""读取DBC元数据补全信号声明、换算无效原始码并识别取值表中的无效码，不读取报文。

每次计划编译按DBC路径共用一次加载；结果冻结为已有SignalDefinition字段。
数值信号不会因存在VAL表而变成文字枚举。重新加载配置才重新推导默认值。
无效值（BUG-AI-009）：invalid_raw_codes按DBC换算成与运行时解码完全相同的值并入invalid_values；
invalid_values中的数值若永远不可能由解码得到，在计划编译时报错并给出正确写法。原比对规则不变。
DBC无效码自动判定（FIX-INVALID-01/E1，用户2026-12-09批准）：取值表文字表示无效（Invalid、Reserved等）的
原始码默认按无效处理，换算成解码值闭区间写入SignalDefinition.invalid_ranges；信号写dbc_invalid: ignore时不判定。
因此CAN信号在计划编译时都会读取一次所属DBC（AGENTS 8.4.2例外），只读定义，不读日志。
"""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import re

from .checks import PlanValidationError
from ..legacy.binding import dbc_candidates
from ..can_dependencies import CANDependencyError, import_can_dependency
from ..dbc_loading import load_dbc_with_labels
from ..sources.bit_fields import BitField, is_bit_field


_PREPARED_DBC = ContextVar('chronaxis_prepared_dbc', default=None)


@contextmanager
def scoped_dbc_cache():
    """在一次 fast 准备期间共享 DBC，嵌套子计划沿用外层缓存，退出即释放。"""
    if _PREPARED_DBC.get() is not None:
        yield
        return
    token = _PREPARED_DBC.set({})
    try:
        yield
    finally:
        _PREPARED_DBC.reset(token)


def load_dbc_entry(path):
    """返回当前准备范围的数据库及取值表原始文字；普通单任务每次调用加载一次。

    参数: path为DBC路径。返回: (cantools数据库, {(报文原始ID, 信号名): {码: 原始字节}})。
    异常: 依赖缺失、文件或解析错误原样传播。fast准备期间同一路径只加载一次。
    """
    cache = _PREPARED_DBC.get()
    cantools = import_can_dependency('cantools')
    if cache is None:
        return load_dbc_with_labels(path, cantools)
    key = Path(path).resolve()
    if key not in cache:
        cache[key] = load_dbc_with_labels(path, cantools)
    return cache[key]


def load_dbc(path):
    """返回当前准备范围的数据库；解析结果与运行时load_dbc_file相同。参数: path为DBC路径。
    返回: cantools数据库。异常: 同load_dbc_entry。"""
    return load_dbc_entry(path)[0]


def _decode_label(data, encoding):
    """按一种编码严格解码取值表文字字节。参数: data为原始字节；encoding为utf-8或gbk。
    返回: 解码文字，失败为None；GBK只接受全部字符属于GB2312常用字符集的结果。异常: 无。
    GB2312的两个字节都在0xA1以上，西文cp1252文字（如“°C”“Über”）的高位字节后面通常跟ASCII字母，不会被当成中文。"""
    try:
        decoded = data.decode(encoding)
        if encoding == 'gbk':
            decoded.encode('gb2312')
    except (UnicodeDecodeError, UnicodeEncodeError):
        return None
    return decoded


def _ideographs(text):
    """统计常用汉字个数。参数: text为文字。返回: int。异常: 无。"""
    return sum('一' <= char <= '鿿' for char in text)


def label_encoding(datas):
    """按一份DBC全部非ASCII取值表文字判断中文编码（FIX-RIGID-01/A1）。

    参数: datas为原始字节序列的可迭代对象。返回: 'utf-8'、'gbk'或None（都不成立或没有非ASCII文字）。异常: 无。
    整份文件用同一种编码，逐条判断会把短的GBK文字误判成UTF-8（如“停止”的GBK字节CD A3 D6 B9恰是两个合法UTF-8字符）。
    两种都能解开全部文字时，取解出常用汉字更多的一种；相等时取UTF-8。
    """
    items = [data for data in datas if not data.isascii()]
    if not items:
        return None
    found = {}
    for encoding in ('utf-8', 'gbk'):
        decoded = [_decode_label(data, encoding) for data in items]
        if all(text is not None for text in decoded):
            found[encoding] = sum(_ideographs(text) for text in decoded)
    if not found:
        return None
    return max(found, key=lambda encoding: (found[encoding], encoding == 'utf-8'))


def readable_label(data, text, encoding=None):
    """把一条取值表文字还原成可读写法（FIX-RIGID-01/A1）。

    参数: data为该文字的原始字节，没有时为None；text为cantools按cp1252读出的文字；
        encoding为label_encoding对整份DBC的判断，None时只按这一条文字判断。
    返回: 可读文字：纯ASCII、编码无法判断或按该编码解不开时保留原文。异常: 无。
    没有原始字节时用原文按cp1252还原字节再判断；含“�”的原文无法还原，保留原样。
    """
    if data is None:
        try:
            data = text.encode('cp1252')
        except UnicodeEncodeError:
            return text
    if data.isascii():
        return text
    if encoding is None:
        encoding = label_encoding((data,))
    decoded = None if encoding is None else _decode_label(data, encoding)
    return text if decoded is None else decoded


def _signal_labels(labels, message, signal):
    """取一个信号全部取值表文字的可读写法。参数: labels为load_dbc_entry的原始文字表；message、signal为cantools对象。
    返回: {整数码: 可读文字}；信号没有取值表时为空dict。异常: 无。
    原始字节按cp1252读出后须与cantools的文字相同才采用，防止VAL_定位与cantools不一致时张冠李戴；
    编码按整份DBC的全部取值表文字判断。"""
    raw_id = message.frame_id | (0x80000000 if message.is_extended_frame else 0)
    found = labels.get((raw_id, signal.name), {})
    encoding = label_encoding(data for pairs in labels.values() for data in pairs.values())
    result = {}
    for code, label in (signal.choices or {}).items():
        text = str(label)
        data = found.get(int(code))
        if data is not None and data.decode('cp1252', errors='replace') != text:
            data = None
        result[int(code)] = readable_label(data, text, encoding)
    return result


def requested_enum_codes(config):
    """在加载 DBC 前定位 enum_code 使用的信号，只解析表达式位置和简单派生别名。

    参数: config 为已归组的分析配置，可能含尚待完整校验的节点。
    返回: 原码别名集合。异常: 完整语法诊断由稍后的统一编译器报告。
    """
    import ast
    derived = config.get('derived', {})
    pending = [config.get(group, ()) for group in ('derived', 'rules', 'calculations', 'message_calculations')]
    names = set()
    while pending:
        item = pending.pop()
        if isinstance(item, (tuple, list)):
            pending.extend(item)
        elif isinstance(item, dict):
            for key, value in item.items():
                if isinstance(value, (list, dict)) and key not in ('metadata', 'parameters'):
                    pending.append(value)
                elif isinstance(value, str) and 'enum_code' in value and key in (
                        'expr', 'signal', 'condition', 'end_condition', 'start_condition', 'exit_condition', 'enter_condition'):
                    try:
                        tree = ast.parse(value, mode='eval')
                    except (SyntaxError, ValueError):
                        continue
                    for node in ast.walk(tree):
                        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and
                                node.func.id == 'enum_code' and len(node.args) == 1 and isinstance(node.args[0], ast.Name)):
                            names.add(node.args[0].id)
    for name in tuple(names):
        seen = set()
        while isinstance(derived, dict) and isinstance(derived.get(name), dict) and name not in seen:
            seen.add(name)
            text = derived[name].get('expr')
            if not isinstance(text, str):
                break
            try:
                expression = ast.parse(text, mode='eval').body
            except (SyntaxError, ValueError):
                break
            if not isinstance(expression, ast.Name):
                break
            name = expression.id
            names.add(name)
    return names


def _derived_targets(derived, names):
    """把只是别名的派生名称（expr恰为一个名称）追到原信号名。参数: derived为配置derived对象；names为名称集合。
    返回: 加入别名指向的信号名后的新集合。异常: 无，语法错误留给统一编译器。"""
    import ast
    result = set(names)
    for name in tuple(names):
        seen = set()
        while isinstance(derived, dict) and isinstance(derived.get(name), dict) and name not in seen:
            seen.add(name)
            text = derived[name].get('expr')
            if not isinstance(text, str):
                break
            try:
                expression = ast.parse(text, mode='eval').body
            except (SyntaxError, ValueError):
                break
            if not isinstance(expression, ast.Name):
                break
            name = expression.id
            result.add(name)
    return result


# 可能含“信号 == 文字”比较的表达式字段，包括预设参数中的条件（FIX-STATE-01）。
_STATE_TEXT_KEYS = ('expr', 'signal', 'condition', 'end_condition', 'start_condition', 'exit_condition', 'enter_condition',
                    'extra_condition', 'alarm_condition', 'request_condition', 'response_condition')


def requested_state_text(config):
    """在加载DBC前找出与状态文字比较的信号，只为它们读取DBC取值表（FIX-STATE-01，按需读取）。

    参数: config为已归组的分析配置，可能含尚待完整校验的节点。
    返回: 信号或别名名称集合：表达式中与字符串字面量作比较的名称，以及充电预设mode_value写了文字时的mode角色信号。
    异常: 无；语法错误由稍后的统一编译器报告。
    只看字面量形状，不判断类型；多读一个取值表不改变结果，漏读只会让文字比较报“没有取值表”。
    """
    import ast
    pending = [config.get(group, ()) for group in ('derived', 'rules', 'calculations', 'message_calculations', 'presets')]
    names = set()
    while pending:
        item = pending.pop()
        if isinstance(item, (tuple, list)):
            pending.extend(item)
        elif isinstance(item, dict):
            for key, value in item.items():
                if isinstance(value, (list, dict)) and key != 'metadata':
                    pending.append(value)
                elif isinstance(value, str) and key in _STATE_TEXT_KEYS and ('"' in value or "'" in value):
                    try:
                        tree = ast.parse(value, mode='eval')
                    except (SyntaxError, ValueError):
                        continue
                    for node in ast.walk(tree):
                        if not isinstance(node, ast.Compare):
                            continue
                        operands = (node.left, *node.comparators)
                        for left, right in zip(operands, operands[1:]):
                            for target, literal in ((left, right), (right, left)):
                                if (isinstance(target, ast.Name) and isinstance(literal, ast.Constant)
                                        and type(literal.value) is str):
                                    names.add(target.id)
    # 充电预设的mode_value写了文字：mode角色显式绑定时取该信号；按语义查找时取全部battery.mode候选。
    for preset in config.get('presets', ()) or ():
        if not isinstance(preset, dict) or preset.get('preset_type') != 'charge_session':
            continue
        value = (preset.get('parameters') or {}).get('mode_value') if isinstance(preset.get('parameters'), dict) else None
        values = value if isinstance(value, list) else [value]
        if not any(type(item) is str for item in values):
            continue
        alias = (preset.get('role_bindings') or {}).get('mode') if isinstance(preset.get('role_bindings'), dict) else None
        if isinstance(alias, str):
            names.add(alias)
        else:
            names.update(item.get('name') for item in _signal_items(config.get('signals', ()))
                         if item.get('semantic_id') == 'battery.mode' and isinstance(item.get('name'), str))
    return _derived_targets(config.get('derived', {}), names)


def _signal_items(signals):
    """展开信号列表（含报文分组中的子信号）。参数: signals为配置signals。返回: 信号对象列表。异常: 无。"""
    result = []
    for item in signals if isinstance(signals, list) else ():
        if isinstance(item, dict) and isinstance(item.get('signals'), list):
            result.extend(child for child in item['signals'] if isinstance(child, dict))
        elif isinstance(item, dict):
            result.append(item)
    return result


def _numeric_dtype(signal):
    """按解码后的数值范围选类型；有浮点缩放就使用float64，不丢弃小数。

    参数: signal为DBC信号定义，包含原位宽、符号及解码倍率/偏移。
    返回: float64、int64或uint64文本。
    异常: ValueError为缩放后整数不能用64位类型表示。
    """
    if signal.is_float or type(signal.scale) is not int or type(signal.offset) is not int:
        return 'float64'
    low = -(2**(signal.length-1)) if signal.is_signed else 0
    high = 2**(signal.length-1)-1 if signal.is_signed else 2**signal.length-1
    limits = sorted((low*signal.scale+signal.offset, high*signal.scale+signal.offset))
    if -(2**63) <= limits[0] and limits[1] < 2**63:
        return 'int64'
    if 0 <= limits[0] and limits[1] < 2**64:
        return 'uint64'
    raise ValueError('the scaled DBC integer does not fit in 64 bits; choose a dtype and check the value range')


def _enum_choices(signal, readable=None):
    """把DBC原码表转换到既有解码值域，不对实际记录再施加一次DBC缩放。

    参数: signal为含choices的DBC信号定义；readable为_signal_labels给出的{原始码: 可读文字}，None时用cantools原文。
    返回: [已解码整数码, 标签]列表；标签用可读文字（GBK/UTF-8中文不再是乱码，FIX-RIGID-01/A1）。
    异常: ValueError为缺少枚举、解码码值含小数或标签为空。
    """
    if not signal.choices:
        raise ValueError('the DBC has no value table for this signal; give choices or choose a numeric dtype')
    result = []
    for code, label in signal.choices.items():
        value = signal.conversion.raw_to_scaled(code, decode_choices=False)
        # 核心枚举编码保持int/bool/str契约；不把浮点物理值截断成整数码。
        if type(value) is not int or signal.is_float:
            raise ValueError('the DBC enum scaling gives decimal values, which enum codes do not support; use a numeric dtype (values are not cut or scaled twice)')
        text = str(label) if readable is None else readable.get(int(code), str(label))
        if not text:
            raise ValueError('the DBC enum labels are empty; give choices')
        result.append([value,text])
    return result


def _raw_limits(signal):
    """信号位长可表示的原始整数范围。参数: signal为cantools信号。返回: (最小, 最大)。异常: 无。"""
    if signal.is_signed:
        return -(1 << (signal.length - 1)), (1 << (signal.length - 1)) - 1
    return 0, (1 << signal.length) - 1


def _scaled(signal, raw):
    """按信号自身换算求原始码的解码值。参数: signal为cantools信号；raw为原始整数。
    返回: 与decode_choices=False、scaling=True的运行时解码相同类型与数值的结果。异常: cantools换算错误传播。"""
    return signal.conversion.raw_to_scaled(raw, decode_choices=False)


def _nearest(value, signal):
    """求最接近value的可解码值。参数: value为int或float；signal为非IEEE浮点的cantools信号。
    返回: (原始码, 解码值)；按换算反推的原始码超出位长范围时为(None, None)。异常: 无。"""
    low, high = _raw_limits(signal)
    if not signal.scale:
        return None, None
    raw = round((value - signal.offset) / signal.scale)
    if not low <= raw <= high:
        return None, None
    return raw, _scaled(signal, raw)


def _unreachable(value, signals):
    """判断一个invalid_values数值是否永远不会由解码得到，并给出修法。

    参数: value为int或float（不含bool）；signals为同一定位的全部候选DBC信号（经典/FD等多份定义）。
    返回: None表示至少一份定义能解码得到完全相同的类型与数值，或含IEEE浮点信号（任意浮点都可能出现，不检查）；
        否则返回(说明, 修法)。异常: 无。
    """
    if any(signal.is_float for signal in signals):
        return None
    for signal in signals:
        raw, exact = _nearest(value, signal)
        if raw is not None and type(exact) is type(value) and exact == value:
            return None
    signal = signals[0]
    low, high = _raw_limits(signal)
    raw, exact = _nearest(value, signal)
    tail = '; you can also exclude invalid codes with valid_range on the decoded values'
    # 数值相等只差类型：原比对按类型与值精确匹配，5.0不会命中整数5。
    if raw is not None and exact == value:
        kind = 'an integer' if type(exact) is int else 'a decimal number'
        return (f'{value!r} in invalid_values has a different type from the decoded DBC values, so it never matches',
                f'the DBC decodes signal {signal.name} as {kind}; write {exact!r}' + tail)
    # 写的是DBC取值表里的原始码：它在位长范围内，但解码后是另一个值。
    if type(value) is int and low <= value <= high:
        code = _scaled(signal, value)
        return (f'{value} in invalid_values is not a value signal {signal.name} can decode to, so it never matches',
                f'{value} looks like a raw DBC code; it decodes to {code!r}. Write it as a raw code with invalid_raw_codes: [{value}], '
                f'or write {code!r} in invalid_values' + tail)
    # 接近某个原始码的解码值，但没有完全相等（例如把1038.3000000000002写成1038.3）。
    if raw is not None:
        return (f'{value!r} in invalid_values is not a value signal {signal.name} can decode to, so it never matches',
                f'the nearest value it can decode to is {exact!r} (raw code {raw}). To exclude that code, write invalid_raw_codes: [{raw}], '
                f'or write {exact!r} in invalid_values' + tail)
    ends = sorted((_scaled(signal, low), _scaled(signal, high)))
    return (f'{value!r} in invalid_values is outside the decoded range {ends[0]!r}~{ends[1]!r} of signal {signal.name}, so it never occurs',
            'check whether the signal or unit is wrong' + tail)


# 表示“无效数据”的取值表文字（不分大小写）。Fault、Error、Init、Default、Unknown是故障/状态信号的正常取值，不在其中。
_INVALID_WORDS = re.compile(r'invalid|reserved|not\s*available|\bsna\b|unused|无效|保留', re.IGNORECASE)
# 文字末尾的标点与空白；“Reserved；”“Reserved~”去掉后再判断。
_TRAILING = '；;，,。.:：、 \t　'


def _label_variants(label):
    """取值表文字的可读写法。参数: label为cantools取值表的值（字符串或NamedSignalValue）。
    返回: 去重后的字符串列表：原文，以及按cp1252还原字节后用UTF-8、GBK严格解码的结果。异常: 无。

    分析运行按cp1252解析DBC，GBK中文会显示为乱码（例如“Reserved£»”即“Reserved；”）；
    这里只为判断文字含义还原，不改变解析结果。还原失败的写法直接跳过。
    """
    text = str(label)
    result = [text]
    try:
        data = text.encode('cp1252')
    except UnicodeEncodeError:
        return result
    for encoding in ('utf-8', 'gbk'):
        try:
            decoded = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if decoded not in result:
            result.append(decoded)
    return result


def _label_kind(label, readable=None):
    """判断一条取值表文字。参数: label同_label_variants；readable为按原始字节还原的可读文字，没有时为None。
    返回: (是否表示无效, 是否以“~”结尾表示一段区间, 用于诊断显示的文字)。异常: 无。

    显示文字优先取按原始字节还原的写法，其次取原文按cp1252还原出的写法（UTF-8在前，再GBK），都没有时用原文；
    以“~”结尾的文字（如“Reserved~”“-600~”）覆盖到下一个码之前。
    """
    variants = [item.strip().rstrip(_TRAILING) for item in _label_variants(label)]
    shown = variants[1] if len(variants) > 1 else variants[0]
    if readable is not None and readable != str(label):
        # 原始字节还原的文字最可靠（UTF-8中被替换成“�”的字节也能还原），放在最前面参与判断和显示。
        variants.insert(0, readable.strip().rstrip(_TRAILING))
        shown = variants[0]
    invalid = any(_INVALID_WORDS.search(item) for item in variants)
    ranged = any(item.endswith('~') for item in variants)
    return invalid, ranged, shown


# 取值表里的数字或数字范围说明，如“800”“-600”“0.5”；末尾的“~”在判断前去掉。
_NUMBER_LABEL = re.compile(r'[+-]?[0-9]+(?:\.[0-9]+)?')


def _numeric_label(label: object) -> bool:
    """判断一条取值表文字是不是数字或以“~”结尾的数字范围说明。参数: label同_label_variants。返回: bool。异常: 无。

    “0~”“800”“-600~”算；“10%”“12 hour”“3400Ω”带了别的字符，不算（它们是档位名，按状态处理）。
    """
    for item in _label_variants(label):
        text = item.strip().rstrip(_TRAILING)
        if text.endswith('~'):
            text = text[:-1].strip()
        if _NUMBER_LABEL.fullmatch(text):
            return True
    return False


def numeric_table_facts(signal: 'cantools.database.Signal') -> tuple:
    """判断一个带取值表的信号是不是“数值信号加说明”，并给出它的无效码（FIX-EXPORT-02，BUG-RESAMPLE-001）。

    参数: signal为带取值表、非IEEE浮点的cantools信号。
    返回: (状态名列表, 无效原始码区间列表[(起始码, 结束码)], 无效解码值闭区间列表[(下界, 上界)])。
        状态名是取值表里既不表示无效、也不是数字或数字范围说明的文字（用于诊断显示的写法，按原始码升序）；
        列表为空表示取值表只是给数值加的说明，信号可以当连续量。两个区间列表逐项对应，口径与分析侧的无效码判定相同。
    异常: cantools换算错误传播。
    """
    states = []
    for code, label in sorted((int(code), label) for code, label in signal.choices.items()):
        invalid, _, shown = _label_kind(label)
        if not invalid and not _numeric_label(label):
            states.append(shown)
    ranges = [(first, last) for first, last, _ in _invalid_raw_ranges(signal)]
    return states, ranges, [_decoded_interval(signal, first, last) for first, last in ranges]


def _invalid_raw_ranges(signal, readable=None):
    """从一个信号的取值表求无效原始码区间。参数: signal为非IEEE浮点的cantools信号；readable同_enum_choices。
    返回: [(起始码, 结束码, 文字), ...]，按码升序、含两端；相邻且文字相同的段合并。没有无效文字时为空。异常: 无。

    规则：文字表示无效的码自身无效；文字以“~”结尾时覆盖到下一个已列出的码之前，最后一项覆盖到位长上限。
    超出位长的码忽略；没有列出的码不判定。
    """
    low, high = _raw_limits(signal)
    items = sorted((int(code), label) for code, label in (signal.choices or {}).items() if low <= int(code) <= high)
    result = []
    for index, (code, label) in enumerate(items):
        invalid, ranged, shown = _label_kind(label, None if readable is None else readable.get(code))
        if not invalid:
            continue
        end = (items[index + 1][0] - 1 if index + 1 < len(items) else high) if ranged else code
        if result and result[-1][2] == shown and result[-1][1] + 1 == code:
            result[-1] = (result[-1][0], end, shown)
        else:
            result.append((code, end, shown))
    return result


def _decoded_interval(signal, first, last):
    """把原始码区间换算成解码值闭区间。参数: signal为cantools信号；first/last为区间两端原始码。
    返回: (下界, 上界)，类型与运行时解码一致；倍率为负时两端对调。异常: cantools换算错误传播。

    换算raw*scale+offset对原始码单调，解码值只取这些端点之间的值，所以闭区间判断与逐码比较等价。
    """
    ends = (_scaled(signal, first), _scaled(signal, last))
    return (min(ends), max(ends))


def _raw_text(first, last, label):
    """诊断中一段原始码的写法。参数: 区间两端与文字。返回: 如“12001～16381（Reserved~）”。异常: 无。"""
    return (f'{first}' if first == last else f'{first}~{last}') + f' ({label})'


class DBCDefaults:
    """一次计划编译内的临时数据库缓存；CAN信号在补全、无效值换算与无效码识别时共用同一次加载。"""
    def __init__(self):
        """创建空缓存，不访问磁盘。

        参数: 无。返回: None。异常: 内存分配错误传播。
        """
        self.databases = {}
        self.labels = {}  # 每份DBC取值表文字的原始字节，与databases同时加载（FIX-RIGID-01/A1）。
        self.failures = {}
        # 每份DBC首次加载失败的原异常；之后需要时直接重报，不再打开文件（AGENTS 8.4.2：每份每次编译至多加载一次）。
        self.load_errors = {}

    def fill(self, raw, config, field, path, *, config_version=4, need_code=False):
        """补全DBC可证明的声明，不重复应用原解码缩放。

        参数: raw为配置；config/field为来源与定位；path为诊断位置；config_version选择规则。
        返回: 独立dict，v4保留DBC原单位作为input_unit。
        异常: PlanValidationError为缺项、歧义、读取或依赖错误。
        """
        from ..core.unit_conversion import require_config_version
        require_config_version(config_version)
        result = dict(raw)
        # 手工映射已明确标签类型，可以直接得出逻辑dtype，不读取DBC作第二次猜测。
        choices = result.get('choices')
        if 'dtype' not in result and type(choices) is list and choices:
            if all(type(pair) is list and len(pair)==2 and type(pair[1]) is str for pair in choices):
                result['dtype']='enum'
            elif all(type(pair) is list and len(pair)==2 and type(pair[1]) is bool for pair in choices):
                result['dtype']='bool'
        needed = [key for key in ('dtype','unit') if key not in result]
        # 目标单位显式填写仍不代表DBC原值已经处于该尺度。
        if 'input_unit' not in result:
            needed.append('input_unit')
        if result.get('dtype') == 'enum' and 'choices' not in result:
            needed.append('choices')
        if need_code:
            needed.append('code_dtype')
        if not needed:
            return result
        try:
            signals = self._signals(config, field, path)
            for name in needed:
                if name == 'dtype':
                    values = [_numeric_dtype(signal) for signal in signals]
                elif name == 'code_dtype':
                    if any(signal.is_float or signal.scale != 1 or signal.offset != 0 for signal in signals):
                        raise ValueError('enum_code needs the raw integer; this DBC is scaled or gives decimal decoded values')
                    values = ['int64' if signal.is_signed else 'uint64' for signal in signals]
                    if 'code_dtype' in raw and any(value != raw['code_dtype'] for value in values):
                        raise ValueError('code_dtype does not match the signedness of the raw DBC integer')
                elif name in ('unit', 'input_unit'):
                    # 无单位定义时标未知，不冒称已核实为V/A或无量纲。
                    values = [signal.unit or ('1' if result.get('dtype') in ('enum','bool') else 'unknown') for signal in signals]
                else:
                    _, readable = self._signals(config, field, path, readable=True)
                    values = [_enum_choices(signal, labels) for signal, labels in zip(signals, readable)]
                if any(value != values[0] for value in values[1:]):
                    raise ValueError(f'the candidate DBC definitions differ in {name}; add the frame type or write {name}')
                result[name] = values[0]
        except PlanValidationError:
            # 该DBC此前已加载失败（_signals报告），保持原来的阻塞诊断，不再包一层“无法补充”。
            raise
        except CANDependencyError as error:
            # 这是来源的安装环境缺项，不要求用户反复修改当前信号字段。
            raise PlanValidationError('$.sources', str(error), error.code,
                hint=error.hint, object_name='source ' + config.name) from error
        except Exception as error:
            # 不吞文件/解析错误，不用猜测值替代无法读取的元数据。
            raise PlanValidationError(path,'cannot fill in the signal settings from the DBC: '+str(error)) from error
        return result

    def _signals(self, config, field, path, *, readable=False):
        """读取当前DBC中该定位的全部候选信号定义（同ID的经典/FD等多份定义），同一路径只加载一次。

        参数: config为CAN来源；field为信号定位；path为诊断位置；readable为True时同时给出取值表可读文字。
        返回: cantools信号列表，顺序同候选报文；readable为True时为(信号列表, 对应的{原始码: 可读文字}列表)。
        异常: PlanValidationError为该DBC此前已加载失败；加载、解析或依赖错误原样传播，由调用方转成配置诊断。
        """
        # 位段信号（BIT-SIGNAL-01）不查DBC：由定位文字还原参数，造一个同类型的信号定义；没有取值表。
        if is_bit_field(field.signal):
            signals = [BitField.parse(field.signal).signal()]
            return (signals, [{}]) if readable else signals
        key = str(config.dbc_path)
        if key in self.failures:
            raise PlanValidationError(path, 'loading the DBC already failed; first fix ' + self.failures[key], 'blocked_dependency')
        if key not in self.databases:
            if key in self.load_errors:
                # 无效码自动判定先试过并失败时不再打开；在本信号位置报告同一原错误（FIX-RIGID-01核对FIX-INVALID-01）。
                self.failures[key] = path
                raise self.load_errors[key]
            try:
                self.databases[key], self.labels[key] = load_dbc_entry(key)
            except Exception as error:
                # 同一次失败文件不因另一个信号再次加载；不缓存跨任务的失败。
                self.failures[key] = path
                self.load_errors[key] = error
                raise
        candidates = dbc_candidates(self.databases[key],field.frame_id,(field.signal,),field.is_extended,field.is_fd)
        signals = [next(s for s in message.signals if s.name==field.signal) for message in candidates]
        if not readable:
            return signals
        return signals, [_signal_labels(self.labels[key], message, signal) for message, signal in zip(candidates, signals)]

    def _checked_signals(self, config, field, path):
        """为无效值核对与无效码识别读取候选信号定义，并把读取错误转成配置诊断。

        参数: config为CAN来源；field为信号定位；path为诊断位置。
        返回: cantools信号列表，顺序同候选报文。
        异常: PlanValidationError：该DBC此前已加载失败（原样）、依赖缺失（归到来源）或DBC无法读取/解析。
        """
        try:
            return self._signals(config, field, path)
        except PlanValidationError:
            raise
        except CANDependencyError as error:
            # 与补全元数据相同：安装环境缺项归到来源，不要求修改信号字段。
            raise PlanValidationError('$.sources', str(error), error.code,
                hint=error.hint, object_name='source ' + config.name) from error
        except Exception as error:
            raise PlanValidationError(path, 'cannot read the signal definitions from the DBC to check invalid values: ' + str(error)) from error

    def dbc_invalid(self, raw, config, field, path):
        """识别DBC取值表中表示无效的码（FIX-INVALID-01/E1，默认开启）。

        参数: raw为已补全的信号配置（读取可选的dbc_invalid）；config/field为CAN来源与定位；path为诊断位置。
        返回: (解码值闭区间元组, 状态, 说明)。状态为'ignored'（用户写了ignore，不读DBC）、'unavailable'（DBC读不到或
            定位不到该信号，说明给出原因）、'float'（IEEE浮点信号，不判定）、'none'（取值表没有表示无效的文字）或'found'
            （说明列出原始码段、文字与解码值）。
        异常: PlanValidationError为dbc_invalid取值错误，或同ID多份定义标出的无效码换算后不同。
        区间端点用与运行时解码相同的换算求得，判断“解码值落在区间内”与逐个原始码比较等价。
        """
        policy = raw.get('dbc_invalid', 'auto')
        if policy not in ('auto', 'ignore'):
            raise PlanValidationError(path + '.dbc_invalid', 'dbc_invalid must be auto or ignore',
                hint='leave it out or write auto to find invalid codes from the DBC value table; write ignore to skip this')
        if policy == 'ignore':
            return (), 'ignored', None
        # 自动判定是默认行为，不能借它把原来由运行时读取链报出的错误（DBC不存在、报文/信号缺失、帧类型不符）
        # 提前成计划错误；读不到时记为unavailable并在validate说明，运行时仍按原路径报错。
        key = str(config.dbc_path)
        if key in self.failures:
            return (), 'unavailable', 'loading the DBC failed earlier'
        try:
            signals, readable = self._signals(config, field, path, readable=True)
        except Exception as error:  # noqa: BLE001 - 任何读取/定位失败都只是“未判定”，不改变原错误出处
            # 本次加载失败不记入共享失败表，后续需要补全的信号仍在自己的位置报告原错误。
            self.failures.pop(key, None)
            return (), 'unavailable', str(error) or type(error).__name__
        # IEEE浮点信号的报文位就是浮点数，取值表的整数键无法对应解码值。
        if any(signal.is_float for signal in signals):
            return (), 'float', None
        found = [_invalid_raw_ranges(signal, labels) for signal, labels in zip(signals, readable)]
        decoded = [tuple(_decoded_interval(signal, first, last) for first, last, _ in segments)
                   for signal, segments in zip(signals, found)]
        # 多份候选定义须标出相同的无效解码值，否则不知道运行时按哪一份判定。
        if any(item != decoded[0] for item in decoded[1:]):
            raise PlanValidationError(path + '.field', f'DBC definitions with the same ID mark different invalid codes for signal {signals[0].name}',
                hint='write the frame type (is_fd, is_extended) in field so the location matches one definition only; or write dbc_invalid: ignore')
        if not found[0]:
            return (), 'none', None
        unit = (' ' + signals[0].unit) if signals[0].unit else ''
        parts = []
        for (first, last, label), (low, high) in zip(found[0], decoded[0]):
            value = f'{low!r}' if low == high else f'{low!r}~{high!r}'
            parts.append(_raw_text(first, last, label)[:-1] + f', decoded value {value}{unit})')
        return decoded[0], 'found', 'raw codes ' + ', '.join(parts)

    def state_labels(self, config, field, path):
        """取数值CAN信号的DBC取值表，供条件中按状态文字比较（FIX-STATE-01）。

        参数: config/field为CAN来源与定位；path为诊断位置。
        返回: ((解码值, 可读文字), ...)，按原始码升序。DBC读不到、定位不到、IEEE浮点信号、没有取值表，
            或同ID的多份定义取值表不同，都返回空元组：此时条件里写文字会在表达式检查中报“没有取值表”。
        异常: 无；读取失败不改变其他信号位置报告原错误的方式（同dbc_invalid）。
        解码值用与运行时解码相同的换算（_scaled），文字用FIX-RIGID-01还原后的可读写法。
        """
        key = str(config.dbc_path)
        if key in self.failures:
            return ()
        try:
            signals, readable = self._signals(config, field, path, readable=True)
        except Exception:  # noqa: BLE001 - 取值表只是附加信息，读不到时不报错，由原读取路径报告
            # 本次失败不记入共享失败表，后续需要补全的信号仍在自己的位置报告原错误。
            self.failures.pop(key, None)
            return ()
        # IEEE浮点信号的报文位就是浮点数，取值表的整数键无法对应解码值。
        if any(signal.is_float for signal in signals):
            return ()
        tables = []
        for signal, labels in zip(signals, readable):
            # 每个原始码换成运行时解码会得到的值；文字优先用还原后的可读写法。
            pairs = tuple((_scaled(signal, code), labels.get(code, str(label)))
                          for code, label in sorted((int(code), label) for code, label in (signal.choices or {}).items()))
            tables.append(pairs)
        # 多份候选定义的取值表不同时不知道运行时按哪一份，不提供文字比较。
        if any(table != tables[0] for table in tables[1:]):
            return ()
        return tables[0]

    def invalid_values(self, raw, config, field, path):
        """把invalid_raw_codes按DBC换算并入invalid_values，并核对invalid_values中的数值能否由解码得到（BUG-AI-009）。

        参数: raw为已补全的信号配置；config/field为CAN来源与定位；path为诊断位置。
        返回: 合并后的无效值元组：原invalid_values在前，原始码换算值在后，相同类型与数值只保留一个。
        异常: PlanValidationError为原始码不是整数、超出位长、DBC为IEEE浮点信号、候选定义换算不一致，
            invalid_values中的数值永远不会命中，或DBC无法读取。
        两项都省略时不打开DBC。换算用cantools的raw_to_scaled，与运行时解码同一计算，类型与数值都与解码结果一致；
        原有invalid_values按类型与值精确比较的规则不变，字符串、布尔与null项不做可命中检查。
        """
        values = list(raw.get('invalid_values', []))
        codes = raw.get('invalid_raw_codes', [])
        if not values and not codes:
            return tuple(values)
        signals = self._checked_signals(config, field, path)
        decoded = []
        for index, code in enumerate(codes):
            where = f'{path}.invalid_raw_codes[{index}]'
            if type(code) is not int:
                raise PlanValidationError(where, 'invalid_raw_codes must be integer raw codes, the numbers in the DBC value table')
            results = []
            for signal in signals:
                # IEEE浮点信号的报文位就是浮点数，没有可按取值表理解的整数原始码。
                if signal.is_float:
                    raise PlanValidationError(where, f'DBC signal {signal.name} is an IEEE float and has no integer raw codes',
                        hint='write decoded values in invalid_values, or use valid_range')
                low, high = _raw_limits(signal)
                if not low <= code <= high:
                    sign = 'signed' if signal.is_signed else 'unsigned'
                    raise PlanValidationError(where, f'raw code {code} is outside the {signal.length}-bit {sign} range {low}~{high} of signal {signal.name}',
                        hint='check the raw codes in the DBC value table and the signal location')
                results.append(_scaled(signal, code))
            # 多份候选定义须换算到同一类型与数值，否则不知道运行时按哪一份比较。
            if any(type(item) is not type(results[0]) or item != results[0] for item in results[1:]):
                raise PlanValidationError(where, f'raw code {code} decodes to different values in DBC definitions with the same ID: {results!r}',
                    hint='write the frame type (is_fd, is_extended) in field so the location matches one definition only')
            decoded.append(results[0])
        for index, value in enumerate(values):
            # bool是int的子类；只检查数值项，字符串、布尔与null保持原样。
            if type(value) not in (int, float):
                continue
            problem = _unreachable(value, signals)
            if problem is not None:
                raise PlanValidationError(f'{path}.invalid_values[{index}]', problem[0], hint=problem[1])
        merged = list(values)
        for value in decoded:
            if not any(type(item) is type(value) and item == value for item in merged):
                merged.append(value)
        return tuple(merged)
