"""检查来源和信号配置，建立静态定位与显式转换声明。

输入是当前配置的sources、signals数组和相对路径基准，输出SourcePlan
与SignalPlan元组。内存原行已在配置中，可核对原顺序和已出现字段；CSV
只保存有序路径和格式，不读取文件表头。时间使用明确单位、公共起点或时区，
原字段保持原文，整数值不先转浮点。valid_for声明有效值最多保持的时间，
省略时取本信号period或运行期DBC周期的三倍。
CAN支持既有单BLF profile与新ASC/原始CSV静态规格，完整原定位保存为规范字段键；
旧表格profile仍报告capability_unavailable。仅需补齐信号元数据时读取DBC，不读日志。
"""

# 配置基准和时基身份使用标准库，无输入扫描。
from hashlib import sha256
from pathlib import Path
# 原模型负责声明范围/值类型/时序顺序门槛。
from ..core.binding import SignalDefinition
from ..core.unit_conversion import affine_conversion, converted_dtype, require_config_version
from ..core.models import MemoryRow, SourceSpec, TimebaseSpec
from ..core.types import SignalDType, TimeType
# CSV只构造配置，不实例化文件读取器。
from ..sources.csv_spec import SignalCSVSpec
from ..sources.can_spec import LegacyCANSpec
from ..sources.mdf_spec import MDFSignalSpec
from ..sources.text_can_spec import CANTextSpec
from ..legacy.records import PROFILE_ID, field_from_dict
# 配置校验严格定位并深冻结元数据。
from .diagnostic_collection import usable_node, collect_node_error
from .checks import (PlanValidationError, absolute_path, array_at, canonical, choice_at, coordinate_at, file_merge_at,
                     duration_at, fixed_zone_minutes, metadata_at, model_at, number_at, object_at, text_at, timezone_at)
from .models import SignalPlan, SourcePlan

# BLF文件头是不带时区的当地日期时间；absolute换算UTC必须知道它的时区，不按电脑地区猜。
BLF_ZONE_REQUIRED = ('reading BLF as absolute needs time.timezone, because the BLF file header holds local time without a time zone, for example +08:00; write UTC to keep the results of 0.1.0 and earlier')
from .signal_validity import declared_valid_for
from .input_defaults import source_defaults, source_reference
from .input_paths import expand_source_files
from .dbc_defaults import DBCDefaults
from .mdf_defaults import MDFDefaults, mdf_field
from .bit_signals import bit_locator
from ..sources.frame_kinds import CAN_TEXT_SOURCES


def decoded_dtype(raw: dict, config: SourceSpec | SignalCSVSpec, field: str, path: str) -> str:
    """确定已解码来源（信号表CSV、内存行）省略dtype时使用的类型（FIX-DTYPE-01）。

    参数:
        raw (dict): 当前信号配置，只读取choices。
        config (SourceSpec | SignalCSVSpec): 来源规格；SourceSpec为内存来源，其余按信号表CSV处理。
        field (str): 信号对应的原字段名。
        path (str): 当前信号的配置位置，用于报错。
    返回:
        str。SignalDType的取值文本，规则依次为：
        1. 填了choices：目标全部是文字为enum，全部是真假值为bool（与CAN信号相同）。
        2. 内存来源：按该字段各行的原生类型定。全部是真假值为bool；全部是整数为int64，
           有值超过int64上限且没有负数时为uint64；整数和小数都有、或只有小数为float64；
           没有任何非空值（含空来源、字段从未出现）为float64。
        3. 信号表CSV：float64。检查配置时不读文件，不按内容猜类型。
    异常:
        PlanValidationError: 内存字段含文字，或真假值与数字混在同一字段，无法确定类型。
    边界:
        只读取配置中已有的内存行，不读取CSV或日志，不加载DBC；不修改任何输入。
        内存行的None表示缺失，不参与定类型。超出64位的整数仍定为整数类型，逐点规范化时记为溢出。
    """
    # 手工映射已明确目标类型，与DBCDefaults.fill对CAN信号的推导相同。
    choices = raw.get('choices')
    if type(choices) is list and choices:
        if all(type(pair) is list and len(pair) == 2 and type(pair[1]) is str for pair in choices):
            return 'enum'
        if all(type(pair) is list and len(pair) == 2 and type(pair[1]) is bool for pair in choices):
            return 'bool'
    # 信号表的单元格是文本，数字列按小数处理；要做位运算、读真假值或状态文字时由用户声明。
    if not isinstance(config, SourceSpec):
        return 'float64'
    # 内存行的值已经是原生类型，直接读取类型，不解析、不转换。
    values = [row.values[field] for row in config.rows if field in row.values and row.values[field] is not None]
    kinds = {type(item) for item in values}
    if str in kinds:
        raise PlanValidationError(path + '.dtype', f'memory field {field} has text, so its type cannot be detected', 'missing_field',
            hint='for state text write dtype: enum and list each text in choices; give true/false values as true/false')
    if bool in kinds:
        if kinds != {bool}:
            raise PlanValidationError(path + '.dtype', f'memory field {field} has both true/false values and numbers, so its type cannot be detected',
                'missing_field', hint='write dtype by meaning: bool for true/false (map number codes with choices), float64 or int64 for numbers')
        return 'bool'
    if float in kinds or not kinds:
        return 'float64'
    # 只剩整数：能放进int64就用int64；有超过int64上限的值且没有负数时用uint64。
    if any(item >= 2 ** 63 for item in values) and all(item >= 0 for item in values):
        return 'uint64'
    return 'int64'


def parse_sources(value, base: Path, bit_users: 'dict | None' = None) -> tuple[SourcePlan, ...]:
    """按声明顺序解析内存、已解码CSV或原始CAN规格，不读取分析文件。

    参数:
        value (list): sources配置数组，每项含名称、来源种类和时间声明。
        base (Path): 相对CSV、BLF及DBC路径的词法解释基准。
        bit_users (dict | None): bit_signals.bit_signal_users的结果，{来源名: [(通道原值或None, 配置位置), ...]}，
            列出用了位段信号（field.bits，BIT-SIGNAL-01）的来源；None或空表示没有位段信号。
    返回:
        tuple[SourcePlan, ...]。至少含一个来源；路径转为绝对定位并保留原顺序。
        内存原行按声明顺序构造，CSV/CAN仅构造配置，文件、表头及DBC尚未核实。
    异常:
        PlanValidationError: 字段、格式、名称、时序、时间基准或来源能力错误，
            保存对应配置位置；未接入来源使用capability_unavailable错误码。
    副作用:
        不打开CSV或DBC；地区时区解析可能访问本机时区数据库。
    """
    # 来源数组保持声明顺序，只有用户明确的目录/通配符会枚举文件名。
    items = array_at(value, '$.sources')
    # dataset分析基准需要至少一个明确来源。
    if not items:
        # 空来源计划无法声明时间坐标。
        raise PlanValidationError('$.sources', 'needs at least one source')
    # 当前计划内登记唯一来源名称。
    result, names = [], set()
    # 原文件和来源顺序保持调用者声明。
    for index, raw in enumerate(items):
        # 每个错误准确定位数组项。
        path = f'$.sources[{index}]'
        if not usable_node(path, raw):
            continue
        try:
            path = f'$.sources[{index}]'
            # 在种类分派前确认基本对象与kind，不忽略未知顶层键。
            if type(raw) is not dict:
                # 不从类名或字符串构建来源。
                raise PlanValidationError(path, 'source must be an object')
            # 仅显式目录/通配符枚举文件名；完整路径仍不stat、不打开业务输入。
            if raw.get('source_type') != 'memory' and ('path' in raw or 'paths' in raw):
                paths, shifts, starts = expand_source_files(raw, base, path, with_starts=True)
                raw = dict(raw, paths=[str(item) for item in paths])
                raw.pop('path', None)
                if shifts is not None:
                    raw['offsets'] = list(shifts)
                # 逐文件start以内部starts随原序文件传递，只由文件项生成，用户不能直接书写。
                if starts is not None:
                    raw['starts'] = list(starts)
            # 这个来源里位段信号写的通道（BIT-SIGNAL-01）；来源名没写时与source_defaults相同取source_序号。
            users = (bit_users or {}).get(raw['name'] if type(raw.get('name')) is str else f'source_{index + 1}', ())
            # 默认仅识别ASC/BLF/MF4，CSV/内存保持明确种类；省略时间不代表自动校时。有位段信号的纯BLF来源取通用入口。
            raw = source_defaults(raw, index, bit_fields=bool(users))
            # 解析补齐后的来源类型，未知值仍由统一选择检查报告。
            source_type = choice_at(raw.get('source_type'), ('memory', 'signal_csv', 'signal_mdf', 'can_asc', 'asc_or_blf', 'can_blf', 'can_mdf', 'legacy_raw_csv', 'raw_can_csv'), path + '.source_type')
            if source_type in CAN_TEXT_SOURCES or source_type == 'signal_mdf':
                # 新路径独立声明格式和连续文件，不冒充旧profile或把原始表当信号表。
                from .text_inputs import parse_mdf_source, parse_text_source
                source=(parse_mdf_source(raw,base,path) if source_type == 'signal_mdf' else
                    parse_text_source(raw,base,path,bit_channel=_bit_channel(users, raw, path)))
                if source.name in names:
                    raise PlanValidationError(path+'.name','duplicate source: '+source.name)
                names.add(source.name); result.append(source)
                continue
            # 其余来源只接受内存、信号CSV及受控BLF读取路径。
            if source_type not in ('memory', 'signal_csv', 'can_blf'):
                # 未支持的来源应在配置阶段拒绝。
                raise PlanValidationError(path + '.source_type', f'{source_type} is not supported; use a raw_can_csv source for raw CSV', 'capability_unavailable')
            # 格式特有字段必须按种类严格限定。
            if source_type == 'can_blf':
                # BLF专用入口不取位段（BIT-SIGNAL-01）；这里只会是用户显式写了source_type: can_blf。
                if users:
                    raise PlanValidationError(path + '.source_type',
                        'signals of this source take bits straight from the frame (field.bits), which source_type: can_blf does not read',
                        hint='delete source_type; the general ASC/BLF reader is then chosen and reads the same BLF files')
                # 逐文件start由ASC/BLF连续来源处理；显式can_blf没有逐文件声明。
                if 'starts' in raw:
                    raise PlanValidationError(path + '.source_type', 'per-file start needs an asc_or_blf source; leave out source_type to choose it automatically')
                # BLF来源使用固定profile、单通道DBC和有序文件路径，只接受声明的读取选项。
                # dbc_by_channel可以省略（FRAME-CONVERT-01）：只导出、转换原帧时用不到DBC。
                raw = object_at(raw, path, ('name', 'source_type', 'time'),
                                ('path', 'paths', 'reader_options', 'metadata', 'decode_scope', 'input_check', 'legacy_profile', 'file_merge',
                                 'dbc_by_channel'))
            else:
                optional = ('metadata',) if source_type == 'memory' else ('path', 'paths', 'encoding', 'delimiter', 'missing_values', 'metadata')
                # memory行或CSV时间列不能省略。
                raw = object_at(raw, path, ('name', 'source_type', 'time', 'rows' if source_type == 'memory' else 'time_column'), optional)
            # 来源名与DSL别名采用统一安全标识规则。
            name = text_at(raw['name'], path + '.name', identifier=True)
            # 重名不能选首项/覆盖。
            if name in names:
                # 精确指出第二次定义位置。
                raise PlanValidationError(path + '.name', f'duplicate source: {name}')
            # 只登记当前计划名称。
            names.add(name)
            # 不接受漂移/隐式机器时区等未定义字段。
            clock = object_at(raw['time'], path + '.time', ('time_type', 'unit'), ('origin', 'offset', 'timezone'))
            # 时间坐标种类与单位独立。
            time_type = choice_at(clock['time_type'], ('relative', 'absolute'), path + '.time.time_type')
            # ISO表示只允许absolute。
            unit = choice_at(clock['unit'], ('s', 'ms', 'us', 'ns', 'ISO8601'), path + '.time.unit')
            blf_zone = None
            if source_type == 'can_blf':
                # 原CAN timestamp固定为秒；文件头是不带时区的当地日期时间，absolute必须声明其时区。
                choice_at(unit, ('s',), path + '.time.unit')
                if time_type == 'absolute':
                    if 'timezone' not in clock:
                        raise PlanValidationError(path + '.time.timezone', BLF_ZONE_REQUIRED, 'missing_field')
                    blf_zone = fixed_zone_minutes(clock['timezone'], path + '.time.timezone')
            # 首版relative必须有明确公共起点声明。
            if time_type == 'relative' and ('origin' not in clock or unit == 'ISO8601' or 'timezone' in clock):
                # 不把原首点0视为公共origin。
                raise PlanValidationError(path + '.time', 'relative needs origin and does not accept ISO8601 or timezone')
            # absolute坐标已经UTC，不接相对origin。
            if time_type == 'absolute' and 'origin' in clock:
                # 防止一来源同时声明两种坐标含义。
                raise PlanValidationError(path + '.time.origin', 'absolute does not accept a relative origin')
            # 同一完整relative origin生成相同ID，absolute统一UTC。
            origin = text_at(clock['origin'], path + '.time.origin') if time_type == 'relative' else None
            # ID来自声明内容，不来自机器、文件名或实际首点。
            clock_id = 'relative_' + sha256(origin.encode('utf-8')).hexdigest()[:16] if origin is not None else 'utc'
            # 固定映射坐标保持定宽纳秒，负offset允许。
            offset = coordinate_at(clock.get('offset', '0s'), path + '.time.offset')
            # naive日期是否可解析由实际显式tz决定。
            tz = timezone_at(clock.get('timezone'), path + '.time.timezone')
            # 型别与origin契约沿用已验时间模型。
            timebase = model_at(TimebaseSpec, path + '.time', clock_id, TimeType(time_type), origin)
            # 规范定位身份包括完整原格式与时间声明。
            identity_input = dict(raw)
            # memory行在配置中已经可见，允许检查原顺序但不补数据。
            if source_type == 'memory':
                # memory行time必须明确单位，不用source.unit解释裸数。
                rows = []
                # 行序号由声明原序生成，不排序。
                for row_index, row in enumerate(array_at(raw['rows'], path + '.rows')):
                    # 行仅time与values，未知字段不忽略。
                    row_path = f'{path}.rows[{row_index}]'
                    # 保留原字段值且拒绝自由行选项。
                    row = object_at(row, row_path, ('time', 'values'))
                    # 原值对象不是自由元数据，但字段名称允许完整原文。
                    if type(row['values']) is not dict:
                        # 不接受不明列排列或假默认值。
                        raise PlanValidationError(row_path + '.values', 'must be an object of source fields')
                    # 单位/日期与时基种类显式配合。
                    time_ns = coordinate_at(row['time'], row_path + '.time', absolute=time_type == 'absolute', tz=tz)
                    # 原标量模型复制只读值映射，不将None补0。
                    rows.append(model_at(MemoryRow, row_path, time_ns=time_ns, values=row['values'], sequence=row_index))
                # SourceSpec检查来源内回退/offset溢出，不重排原行。
                config = model_at(SourceSpec, path, name=name, timebase=timebase, rows=tuple(rows), offset_ns=offset)
            else:
                # 文件路径必须且只能使用一种明确写法。
                if ('path' in raw) == ('paths' in raw):
                    # 文件选择已在前面展开，不在这里重复扫描目录或拼接两组路径。
                    raise PlanValidationError(path, 'write exactly one of path and paths')
                # path单项和paths数组归一为严格原序tuple。
                raw_paths = [raw['path']] if 'path' in raw else array_at(raw['paths'], path + '.paths')
                # 词法绝对化不检查文件存在，配置目录作为明确基准。
                paths = tuple(absolute_path(item, base, f'{path}.paths[{i}]') for i, item in enumerate(raw_paths))
                if source_type == 'can_blf':
                    # 每个来源按声明顺序读取1至4096个BLF文件，不扫描目录或忽略额外路径。
                    if not 1 <= len(paths) <= (4096):
                        raise PlanValidationError(path + '.paths', 'a BLF source needs 1 to 4096 file paths in order')
                    profile = choice_at(raw.get('legacy_profile', PROFILE_ID), (PROFILE_ID,), path + '.legacy_profile')
                    options = object_at(raw.get('reader_options', {}), path + '.reader_options', (),
                        ('decode_policy',))
                    channel_text = channel = dbc_path = None
                    if 'dbc_by_channel' in raw:
                        dbc = raw['dbc_by_channel']
                        if type(dbc) is not dict or len(dbc) != 1:
                            raise PlanValidationError(path + '.dbc_by_channel', 'this CAN source needs exactly one channel-to-DBC entry')
                        channel_text = next(iter(dbc))
                        from .channels import channel_index
                        channel = channel_index(channel_text, path + '.dbc_by_channel', key=True)
                        dbc_path = absolute_path(dbc[channel_text], base, path + '.dbc_by_channel.' + channel_text)
                    # model_at的path参数表示错误位置；源模型path按位置传递，避免同名冲突。
                    config = model_at(LegacyCANSpec, path, name, paths[0], dbc_path,
                        channel, timebase, unit, offset, profile,
                        choice_at(raw.get('decode_scope', 'requested'), ('all', 'requested'), path + '.decode_scope'),
                        choice_at(raw.get('input_check', 'auto'), ('auto', 'full'), path + '.input_check'),
                        paths if len(paths)>1 else (),
                        choice_at(options.get('decode_policy','strict'),
                            ('strict','partial','legacy'),path+'.reader_options.decode_policy'),
                        file_merge=file_merge_at(raw, path),
                        timezone_offset_minutes=blf_zone)
                    # 默认按实际需求执行，不回填raw；实际执行策略还进入来源描述和运行证明。
                    # 实际绝对定位进入来源声明身份，不读取路径内容或猜测DBC元数据。
                    if dbc_path is not None:
                        identity_input['dbc_by_channel'] = {channel_text: str(dbc_path)}
                else:
                    # missing标记精确匹配，包括空字符串，不strip或猜NA。
                    missing = array_at(raw.get('missing_values', ['']), path + '.missing_values')
                    # SignalCSVSpec检查空paths/编码/分隔符/重复标记，无输入I/O。
                    config = model_at(SignalCSVSpec, path, name=name, paths=paths, timebase=timebase,
                                      time_column=text_at(raw['time_column'], path + '.time_column'), unit=unit, offset_ns=offset,
                                      timezone=tz, encoding=raw.get('encoding', 'utf-8-sig'), delimiter=raw.get('delimiter', ','), missing_values=tuple(missing))
                # 实际定位身份使用已解析绝对路径，仍保留数组原序。
                identity_input['paths'] = [str(item) for item in paths]
                # 两种等价路径输入形式不保留冗余path键。
                identity_input.pop('path', None)
            # 自由元数据深冻结，不向reader转发未定义键。
            metadata = metadata_at(raw.get('metadata', {}), path + '.metadata')
            # 构造来源声明模型；文件存在性和实际列仍留待读取核实。
            result.append(SourcePlan(name, source_type, config, unit, clock.get('timezone'), canonical(identity_input), metadata))
        except PlanValidationError as error:
            collect_node_error(error, path, raw)
    # 不保留用户可变列表引用。
    return tuple(result)


def _bit_channel(users: 'list | tuple', raw: dict, path: str) -> 'int | None':
    """没有dbc_by_channel的文本CAN来源，从位段信号取得要解码的通道（BIT-SIGNAL-01）。

    参数: users为这个来源里位段信号的(通道原值或None, 通道的配置位置)；raw为来源配置；path为来源的配置位置。
    返回: 0基通道；来源写了dbc_by_channel、没有位段信号，或位段信号都没写通道时为None
        （都没写通道的情况由parse_signals在信号位置报“要写channel”）。
    异常: PlanValidationError为通道写法不合法，或同一来源的位段信号写了不同的通道。
    """
    if not users or 'dbc_by_channel' in raw:
        return None
    from .channels import channel_index
    found = sorted({channel_index(value, where) for value, where in users if value is not None})
    if len(found) > 1:
        raise PlanValidationError(path, 'bit-field signals of this source are on several channels: ' + ', '.join(str(item + 1) for item in found)
                                  + '; one source decodes one channel',
                                  hint='write one source per channel (the same files can be listed in both) and give each signal its source')
    return found[0] if found else None


def parse_signals(value, sources: tuple[SourcePlan, ...], *, config_version: int = 4,
                  enum_codes=(), state_text=()) -> tuple[SignalPlan, ...]:
    """检查原字段到简单别名的转换与有效期声明。

    参数:
        value (list): signals配置数组，声明来源、原字段、类型、单位及可选period/valid_for。
        sources (tuple[SourcePlan, ...]): 当前计划已经解析的来源。
        config_version (int): 当前仅支持4；只在两个系数都缺省时自动推导。
        state_text (Collection[str]): 与状态文字比较的信号名（FIX-STATE-01）；只为这些数值CAN信号读取DBC取值表。
    返回:
        tuple[SignalPlan, ...]。保持信号顺序，choices原编码类型保留，
        valid_for转为正整数纳秒；缺省且等待DBC时保存None，转换和可选语义按核心模型检查。
    异常:
        PlanValidationError: 结构、来源、字段、类型、单位、有效期或转换契约错误。
    边界:
        非空内存可检查字段；CSV/CAN日志不读。缺省CAN元数据只读取DBC。
        本函数保存有效期声明，不保持信号值或执行过期判断。
    """
    # 版本在配置构建时确定，低层模型不猜系数是否被用户省略。
    require_config_version(config_version)
    # 来源定位表仅当前计划有效。
    source_map = {item.name: item for item in sources}
    defaults, measured = DBCDefaults(), MDFDefaults()
    try:
        return _parse_signals(value, sources, source_map, defaults, measured, config_version, enum_codes, state_text)
    finally:
        measured.close()


def _parse_signals(value: list, sources: tuple, source_map: dict, defaults: DBCDefaults, measured: MDFDefaults, config_version: int, enum_codes: object, state_text: object) -> tuple:
    """parse_signals的正文。参数: source_map (dict): 来源名→来源；defaults (DBCDefaults): 本次编译共用的DBC；measured (MDFDefaults): 本次编译共用的测量文件；
        value (list): signals的内容；sources (tuple): 全部来源；config_version (int): 配置版本；enum_codes (object): 被enum_code明确引用的状态信号名；
        state_text (object): 与状态文字比较的信号名；后五项的细节见parse_signals。返回: SignalPlan元组。异常: PlanValidationError。"""
    # 信号原顺序保留，唯一性由声明绑定统一检查。
    result = []
    # 可选项来自当前配置schema，不开放自由质量或额外有效期政策。
    optional = ('valid_for', 'period', 'input_unit', 'scale', 'offset', 'sample_policy', 'same_time_policy', 'choices', 'valid_range', 'invalid_values',
                'invalid_raw_codes', 'dbc_invalid',
                'sign_convention', 'measurement_location', 'mapping_version', 'semantic_id', 'semantic_contract_version', 'metadata')
    # 不将字符串解释为signal迭代器。
    from .signal_groups import signal_entries
    for raw, path in signal_entries(value):
        # 未登记的字段明确报错，不能静默忽略拼写错误或已删除的旧参数。
        if not usable_node(path, raw):
            continue
        try:
            raw = object_at(raw, path, ('name', 'field'), optional + ('source','dtype','unit','code_dtype'))
            # time、elapsed、time_of_day是规则条件里的时间名（TIME-COND-01），信号不能用；写法不合规的名字留给后面的名称检查。
            if type(raw['name']) is str:
                from .time_conditions import require_not_time_name
                require_not_time_name(raw['name'], path + '.name', 'signal')
            if 'input_unit' in raw and raw['input_unit'] is None:
                raise PlanValidationError(path + '.conversion.input_unit',
                    'input_unit cannot be null; leave the field out when there is no input unit')
            if 'dtype' in raw:
                choice_at(raw['dtype'],tuple(item.value for item in SignalDType),path+'.dtype')
            if 'unit' in raw:
                text_at(raw['unit'],path+'.unit')
            # 来源名本身是简单标识符。
            source = source_reference(raw, sources, path)
            # 不靠相同semantic_id推测来源。
            if source not in source_map:
                # static也必须唯一定位当前来源。
                raise PlanValidationError(path + '.source', f'unknown source: {source}','invalid_reference',
                    hint='write a name defined in sources: '+', '.join(source_map))
            # memory行已在配置内可见时检查实际字段，不为CSV额外读表头。
            config = source_map[source].config
            # DBC或测量文件没有给单位、补成了unknown时的说明，只用于换算失败时给出具体修法（AI-PROG-01/B3）。
            signal_without_unit = None
            # DBC取值表无效码识别结果（FIX-INVALID-01/E1）；非DBC信号保持空区间与None状态。
            invalid_ranges, dbc_invalid_status, dbc_invalid_note = (), None, None
            # 数值CAN信号的DBC取值表（FIX-STATE-01）；非DBC信号为空。
            state_labels = ()
            # 位段信号（BIT-SIGNAL-01）：field里用bits代替signal，不查DBC；DBC信号与非CAN来源保持None。
            bit_field = None
            if isinstance(config, (LegacyCANSpec,CANTextSpec)):
                field_raw = raw['field']
                if type(field_raw) is dict:
                    # bits换成定位模型里的signal文字；没有bits时只核signal没有占用位段的保留前缀。
                    field_raw, bit_field = bit_locator(field_raw, path + '.field')
                if bit_field is None:
                    # 信号要按DBC解码：来源没有DBC时在这里报错（FRAME-CONVERT-01）。
                    require_dbc(sources, source, 'signal ' + str(raw['name']))
                elif 'period' in raw:
                    # 位段信号声明的周期随定义一起传给读取器，相当于DBC报文的周期：计算间隔选“按报文周期”时用它。
                    from dataclasses import replace as _with
                    bit_field = _with(bit_field, period_ns=duration_at(raw['period'], path + '.period', positive=True))
                    field_raw = dict(field_raw, signal=bit_field.name)
                # 原CAN定位严格复用六字段模型；只保存规范键，不把点号原名变成DSL属性。
                # 当前来源只有一个DBC通道；省略时继承，显式错误仍由原模型检查。
                if type(field_raw) is dict:
                    field_raw = dict(field_raw)
                    from .channels import channel_index
                    if 'channel' not in field_raw and config.channel is None and bit_field is not None:
                        # 没有DBC的来源没有可继承的通道：位段信号必须自己写（来源编译时已从这些通道取得解码通道）。
                        raise PlanValidationError(path + '.field.channel',
                            f'source {source} has no dbc_by_channel, so the channel of this signal must be written', 'missing_field',
                            hint='write channel in field (or on the frame group), for example channel: 1; the first channel is 1')
                    field_raw['channel'] = (channel_index(field_raw['channel'], path + '.field.channel')
                                            if 'channel' in field_raw else config.channel)
                locator = model_at(field_from_dict, path + '.field', field_raw)
                if locator.channel != config.channel:
                    raise PlanValidationError(path + '.field.channel', 'the signal channel must match the one DBC channel of the source'
                        if config.dbc_path is not None else 'all bit-field signals of one source must be on the same channel')
                if bit_field is not None:
                    # 位段信号没有DBC可查：单位就是用户写的unit；无效码自动判定靠DBC取值表，这里没有。
                    if 'dbc_invalid' in raw:
                        raise PlanValidationError(path + '.dbc_invalid', 'dbc_invalid only applies to signals decoded with a DBC; a bit-field signal has no value table',
                            hint='delete this field; write the invalid raw codes in invalid_raw_codes, or use valid_range')
                    if 'input_unit' not in raw and 'unit' in raw:
                        raw = dict(raw, input_unit=raw['unit'])
                declared_input_unit = 'input_unit' in raw
                raw = defaults.fill(raw,config,locator,path,config_version=config_version,need_code=raw['name'] in enum_codes)
                # 无效值（BUG-AI-009）：原始码按DBC换算并入invalid_values，永远不会命中的invalid_values在此报错。
                # 两项都省略时不打开DBC；返回值替换配置中的invalid_values，invalid_raw_codes不再向下传。
                if 'invalid_values' in raw or 'invalid_raw_codes' in raw:
                    raw = dict(raw, invalid_values=list(defaults.invalid_values(dict(raw,
                        invalid_values=array_at(raw.get('invalid_values', []), path + '.invalid_values'),
                        invalid_raw_codes=array_at(raw.get('invalid_raw_codes', []), path + '.invalid_raw_codes')),
                        config, locator, path)))
                # 默认按DBC取值表自动判定无效码；写dbc_invalid: ignore时不读取取值表。位段信号没有取值表，不判定。
                if bit_field is None:
                    invalid_ranges, dbc_invalid_status, dbc_invalid_note = defaults.dbc_invalid(raw, config, locator, path)
                # 取值表供条件中写状态文字；枚举信号的文字已在choices中，这里只为数值信号保留。
                # 只为条件或预设中实际与文字比较的信号读取，没有用到时不打开DBC（按需读取）。
                if raw.get('dtype') != 'enum' and raw['name'] in state_text:
                    state_labels = defaults.state_labels(config, locator, path)
                # 用户未写输入单位且公共补全得到unknown，说明DBC未给单位；不改变补全结果本身。
                if bit_field is None and not declared_input_unit and raw.get('input_unit') == 'unknown':
                    signal_without_unit = f'the DBC gives signal {locator.signal} no unit'
                try:
                    # 规范定位也受CAN读取协议的有界JSON约束；生成失败仍归为当前位置的配置错误。
                    field = locator.key
                except (TypeError, ValueError) as error:
                    raise PlanValidationError(path + '.field', str(error)) from error
            else:
                # 信号表与内存只接受字段名；测量文件还可以写明是哪一组的通道。
                located = mdf_field(raw['field'], path + '.field') if isinstance(config, MDFSignalSpec) else None
                field = text_at(raw['field'], path + '.field') if located is None else located.key
                # 原始码只对DBC解码的CAN信号有意义；已解码数据直接在invalid_values写原值。
                if 'invalid_raw_codes' in raw:
                    raise PlanValidationError(path + '.invalid_raw_codes',
                        'invalid_raw_codes only applies to CAN signals decoded with a DBC (ASC, BLF, MF4, raw CAN CSV)',
                        hint='for a decoded signal table or in-memory data, write the values from the table in invalid_values')
                # 已解码数据没有DBC取值表，自动判定无从谈起；写了就指出，避免误以为已排除无效码。
                if 'dbc_invalid' in raw:
                    raise PlanValidationError(path + '.dbc_invalid',
                        'dbc_invalid only applies to CAN signals decoded with a DBC (ASC, BLF, MF4, raw CAN CSV)',
                        hint='for a decoded signal table or in-memory data, delete this field; if needed, write the invalid values from the table in invalid_values')
                if located is not None:
                    # 测量文件自己写着单位、类型与状态文字：没写的从通道描述里取（MF4-01/C2）。
                    declared_input_unit = 'input_unit' in raw
                    raw, field, state_labels = measured.fill(raw, config, located, path, need_code=raw['name'] in enum_codes, need_text=raw['name'] in state_text)
                    if not declared_input_unit and raw['input_unit'] == 'unknown':
                        signal_without_unit = f'the file gives channel {located} no unit'
                # 单位没有可靠的默认来源，仍须填写；类型省略时由程序确定（FIX-DTYPE-01）。
                if 'unit' not in raw:
                    raise PlanValidationError(path + '.unit','decoded data have no DBC metadata; give unit', 'missing_field')
                if 'dtype' not in raw:
                    raw = dict(raw, dtype=decoded_dtype(raw, config, field, path))
            # 空memory无实际字段证明，保留空观测状态供报告。
            if isinstance(config, SourceSpec) and config.rows and not any(field in row.values for row in config.rows):
                # 不造虚拟字段通过T39。
                raise PlanValidationError(path + '.field', f'memory field does not exist: {field}')
            # CAN缺省值已由DBC元数据推导；不扫描日志猜数据类型。
            dtype = choice_at(raw['dtype'], tuple(item.value for item in SignalDType), path + '.dtype')
            # choices用二元JSON数组保存int/bool/str编码类型，避免对象键字符串化。
            choices = []
            # 每个明确映射均保留原序和原类型。
            for choice_index, pair in enumerate(array_at(raw.get('choices', []), path + '.choices')):
                # 不接无类型字典编码或错长度配对。
                if type(pair) is not list or len(pair) != 2:
                    # 核心随后继续检查标签域与重复编码。
                    raise PlanValidationError(f'{path}.choices[{choice_index}]', 'each choices item must be a pair [code, label]')
                # 仅冻结结构，不做bool truthiness或整数float转换。
                choices.append(tuple(pair))
            # 范围若存在必须保持二端点原数值。
            valid_range = tuple(array_at(raw['valid_range'], path + '.valid_range')) if 'valid_range' in raw else None
            # 用户有效期优先；信号周期乘三只决定保持上限，不改报文实际时间。
            # 位段信号没有DBC周期可借：valid_for与period至少写一个（BIT-SIGNAL-01）。
            valid_for_ns = declared_valid_for(raw, path,
                dbc_available=isinstance(config, (LegacyCANSpec, CANTextSpec)) and bit_field is None)
            # 只在两个系数均省略时生成完整换算；显式一个系数则其余按身份默认。
            scale, offset = raw.get("scale", 1), raw.get("offset", 0)
            original_dtype = SignalDType(dtype)
            if "scale" not in raw and "offset" not in raw:
                if signal_without_unit is not None and raw["unit"] != 'unknown':
                    # DBC无单位却写了目标单位：推导必然失败。直接指出原因和输入单位写法，判定与原来相同。
                    try:
                        affine_conversion(raw["input_unit"], raw["unit"])
                    except ValueError as error:
                        raise PlanValidationError(path + ".conversion",
                            f'{signal_without_unit}, so it cannot be converted to {raw["unit"]}',
                            hint="for a signal without a unit (direction, mode, count) write conversion: {input_unit: '1'}; with a physical unit, write the unit of the decoded value in conversion.input_unit and it is converted to unit") from error
                scale, offset, _ = model_at(affine_conversion, path + ".conversion",
                    raw.get("input_unit", raw["unit"]), raw["unit"])
            dtype = model_at(converted_dtype, path + ".dtype", original_dtype, scale, offset).value
            # 文字换成解码值只在没有额外换算时成立；做了换算（scale或offset不为默认）或不是数值类型时不提供。
            if scale != 1 or offset != 0 or SignalDType(dtype) not in (SignalDType.INT64, SignalDType.UINT64, SignalDType.FLOAT64):
                state_labels = ()
            # core检查所有声明转换及语义，额外factor只在解码输出之后应用一次。
            definition = model_at(SignalDefinition, path, name=raw['name'], source=source, field=field,
                                  dtype=SignalDType(dtype), unit=raw['unit'], valid_for_ns=valid_for_ns,
                                  input_unit=raw.get('input_unit'), scale=scale, offset=offset, choices=tuple(choices),
                                  config_version=config_version, input_dtype=original_dtype,
                                  code_dtype=SignalDType(choice_at(raw['code_dtype'], ('int64','uint64'), path+'.code_dtype'))
                                  if 'code_dtype' in raw else None,
                                  valid_range=valid_range, invalid_values=tuple(array_at(raw.get('invalid_values', []), path + '.invalid_values')),
                                  invalid_ranges=invalid_ranges, dbc_invalid_status=dbc_invalid_status, dbc_invalid_note=dbc_invalid_note,
                                  state_labels=state_labels,
                                  sample_policy=raw.get('sample_policy', 'backward_hold'), same_time_policy=raw.get('same_time_policy', 'error'),
                                  semantic_id=raw.get('semantic_id'), semantic_contract_version=raw.get('semantic_contract_version'),
                                  mapping_version=raw.get('mapping_version'), sign_convention=raw.get('sign_convention'), measurement_location=raw.get('measurement_location'))
            # 自由metadata不作为隐藏转换或质量策略。
            result.append(SignalPlan(definition, metadata_at(raw.get('metadata', {}), path + '.metadata')))
        except PlanValidationError as error:
            collect_node_error(error, path, raw)
    # 全部契约已经冻结，不依赖用户列表生命周期。
    return tuple(result)


def require_dbc(sources: 'Iterable[SourcePlan]', name: str, user: str) -> None:
    """用到CAN来源的DBC前核对它写了dbc_by_channel（FRAME-CONVERT-01：只导出、转换原帧时DBC可以省略）。

    参数:
        sources (Iterable[SourcePlan]): 计划里按配置先后排列的来源。
        name (str): 被用到的来源名。
        user (str): 用到它的配置项说明，例如“信号pack_current”，写进报错。
    返回: None（来源不是CAN、不存在或写了DBC时都不报错，其余检查由调用方负责）。
    异常: PlanValidationError，位置为$.sources[序号].dbc_by_channel，说明是哪个配置项要按DBC解码这个来源的报文。
    """
    for index, source in enumerate(sources):
        if source.name == name and getattr(source.config, 'dbc_path', False) is None:
            raise PlanValidationError(f'$.sources[{index}].dbc_by_channel',
                f'{user} needs to decode frames of source {name}, but this source has no dbc_by_channel; map its channels to DBC files, '
                'for example dbc_by_channel: {"1": vehicle.dbc}. It can be left out only when raw frames are just exported or converted', 'missing_field')
