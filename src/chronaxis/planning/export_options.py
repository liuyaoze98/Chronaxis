"""解释独立的信号CSV和CAN报文输出选项，默认均关闭。

只构造已实现低层导出的类型化规格；不加载DBC、不读取输入或输出文件。
信号分类使用明确别名，报文重建用明确原字段，范围引用既有会话或窗口。
日期规则按用户确认检查，未支持的选项严格拒绝，不让schema接受空实现。
"""

from dataclasses import dataclass

from ..core.types import SignalDType
from ..results.signal_exports import SignalCSVExportSpec
from ..results.signal_grid import SignalGridSpec
from ..results.frame_exports import FrameExportSpec, split_output_names
from ..results.frame_names import FORMATS, HINT, fill_name, name_template
from ..results.frame_rebuild import FrameGridSpec
from ..results.frame_patch import FrameRebuildRule
from .checks import (PlanValidationError,array_at,choice_at,coordinate_at,duration_at,fixed_zone_minutes,model_at,object_at,text_at)
from ..core.validation import require_identifier
from ..sources.frame_kinds import CAN_SOURCES


@dataclass(frozen=True)
class SignalCSVOutput:
    """保存信号导出（signal_csv或signal_mf4）的规格及范围，不拥有运行时历史或文件。"""

    spec: SignalCSVExportSpec
    scope: str = 'session'
    window: str | None = None
    period_driver: str | None = None  # 仅DBC信号网格，已解析的原始报文别名。

    def __post_init__(self):
        """校验冻结声明，typed构造同样受约束。参数: 字段。返回: None。异常: 类型/范围错。
        """
        if type(self.spec) is not SignalCSVExportSpec:
            raise TypeError('a signal export needs a SignalCSVExportSpec')
        _typed_scope(self.scope,self.window)
        if self.period_driver is not None:
            require_identifier(self.period_driver,'resampling.period.driver')
        if (self.period_driver is not None)!=(self.spec.resampling is not None and self.spec.resampling.period_ns is None):
            raise ValueError('a DBC signal grid needs a resolved driver, and a fixed grid cannot have one')


@dataclass(frozen=True)
class CANFramesOutput:
    """保存一个来源的原始/重建帧输出规格，与信号表的网格和开关独立。"""

    source: str
    spec: FrameExportSpec
    scope: str = 'session'
    window: str | None = None
    resampling: FrameGridSpec | None = None
    rules: tuple[FrameRebuildRule,...] = ()
    edits: tuple = ()  # 按信号改写（CAN-TOOLS-03/C2）：results.frame_edit.EditRequest元组，按列出的先后；没写时为空元组。
    fix_counter_checksum: 'bool | None' = None  # 计数器与校验码校正的开关（C3）；没写时为None。
    protection: object = None  # 打开校正时为results.frame_protection.ProtectionSet（各报文的计数器、校验码与算法）；没打开时为None。

    def __post_init__(self):
        """校验来源、独立规格和重建规则。参数: 字段。返回: None。异常: 类型/范围错。
        """
        require_identifier(self.source,'can_frames.source'); _typed_scope(self.scope,self.window,allow_all=True)
        if type(self.spec) is not FrameExportSpec or self.resampling is not None and type(self.resampling) is not FrameGridSpec:
            raise TypeError('can_frames needs a frozen frame spec and an optional grid')
        if type(self.rules) is not tuple or len(self.rules)>4096 or any(type(r) is not FrameRebuildRule for r in self.rules):
            raise TypeError('rebuild rules must be a finite tuple of FrameRebuildRule')
        if self.rules and self.resampling is None:
            raise ValueError('rebuild rules need resampling to be on')
        identities={(r.channel,r.frame_id,r.is_extended,r.is_fd) for r in self.rules}
        if len(identities)!=len(self.rules) or self.resampling is not None and not self.rules and self.resampling.unknown_policy!='nearest':
            raise ValueError('duplicate rebuild rules, or no rule that can run')
        # 改写不与重采样同用：重建的帧再改写，语义不清（CAN-TOOLS-03决定第16项）。
        if type(self.edits) is not tuple or self.edits and self.resampling is not None:
            raise ValueError('edits must be a tuple and cannot be combined with resampling')


def _typed_scope(scope,window,*,allow_all=False):
    """核typed范围与窗口配对。参数: scope/window。返回: None。异常: 不支持或组合错误。
    """
    if scope not in ('session','segments') or scope=='session' and window is not None:
        raise ValueError('Invalid export range')
    if scope=='segments' and not (allow_all and window is None):
        require_identifier(window,'exports.window')


def signal_outputs(outputs: 'OutputPlan') -> tuple:
    """本次要写的信号导出。参数: outputs (OutputPlan): 输出声明。返回: (名字, SignalCSVOutput)的元组，名字为signal_csv或signal_mf4；没有时为空。异常: 无。"""
    return tuple((name,option) for name,option in (('signal_csv',outputs.signal_csv),('signal_mf4',outputs.signal_mf4)) if option is not None)


def require_export_options(plan):
    """核typed选项引用当前来源/信号/窗口，不读DBC。参数: plan。返回: None。异常: 声明或引用错误。
    """
    windows={w.window_id for w in plan.windows}; definitions={s.definition.name:s.definition for s in plan.signals}
    for export_type,expected in (('signal_csv',SignalCSVOutput),('signal_mf4',SignalCSVOutput),('can_frames',CANFramesOutput)):
        option=getattr(plan.outputs,export_type)
        if option is None:
            continue
        if type(option) is not expected:
            raise TypeError(export_type+' needs a frozen typed output setting')
        option.__post_init__()
        if option.scope=='segments' and not ((export_type=='can_frames') and (option.window is None)) and option.window not in windows:
            raise ValueError('the export window is not defined in this plan')
        if export_type!='can_frames':
            if any(name not in definitions for name in option.spec.signals):
                raise ValueError('the exported signal is not defined in this plan')
            if option.spec.resampling is not None and any(definitions[name].dtype not in
                    (SignalDType.FLOAT64,SignalDType.INT64,SignalDType.UINT64) for name in option.spec.resampling.continuous):
                raise ValueError('state and enum signals cannot be linearly interpolated')
            if option.period_driver is not None:
                _signal_grid_driver(definitions,plan.sources,option.spec.resampling.continuous,option.period_driver,'$.outputs.'+export_type)
        else:
            source=next((s for s in plan.sources if s.name==option.source),None)
            if source is None or source.source_type not in CAN_SOURCES:
                raise ValueError('frame export needs a CAN source of this plan')
            _require_frame_direction(source)
            if any(rule.channel!=source.config.channel for rule in option.rules):
                raise ValueError('the rebuilt frame channel differs from the source')
            # 直接构造的计划同样在运行前核对报文文件名（FRAME-CONVERT-01：必填、占位符、分开写出时各源文件的名字）。
            check_frame_names(option.spec,source,option.scope,windows)


def check_frame_names(spec: FrameExportSpec, source: 'SourcePlan', scope: str, windows: 'Iterable') -> None:
    """在计划阶段核对报文导出的文件名（FRAME-CONVERT-01），不等读完文件才失败。

    参数:
        spec (FrameExportSpec): 写出规格，name为用户给的名字。
        source (SourcePlan): 被导出的CAN来源。
        scope (str): 'session'整会话或'segments'按窗口片段。
        windows (Iterable): 计划里的窗口（WindowPlan或窗口名文字），按窗口导出时用来试填{window}。
    返回: None。
    异常: ValueError为没有名字；名字不合frame_names.name_template的规则（整会话不能用{window}、{n}，合成一个文件不能用{source}，
        多个源文件分开写出必须有{source}）；填入后过长、含不允许的字符或各源文件的名字重名。
    做法: 窗口名与片段号要到运行时才确定，这里用计划里最长的窗口名与“9999”试填，核对长度与字符；{range}只属于转换命令，这里不可用。
    """
    if spec.name is None:
        raise ValueError('frame export needs name: the output file name without extension, for example name: charge_session; ' + HINT)
    files = source_file_paths(source)
    allowed = (('source',) if spec.split else ()) + (('window', 'n') if scope == 'segments' else ())
    required = ('source',) if spec.split and len(files) > 1 else ()
    template = name_template(spec.name, spec.format, allowed=allowed, required=required)
    names = [getattr(item, 'window_id', item) for item in windows]
    sample = {'window': max(names, key=len, default='w'), 'n': 9999} if scope == 'segments' else {}
    if spec.split:
        filled = template.replace('{window}', str(sample.get('window', ''))).replace('{n}', str(sample.get('n', '')))
        split_output_names(files, spec.format, filled)
    else:
        fill_name(template, spec.format, **sample)


def source_file_paths(source: 'SourcePlan') -> 'tuple[Path, ...]':
    """取出一个CAN来源按配置先后展开后的各个文件路径，供分开写出时命名。

    参数: source为CAN来源的SourcePlan（配置为CANTextSpec或LegacyCANSpec）。
    返回: Path元组。异常: 无；不读取文件。
    CANTextSpec的inputs是逐文件声明；显式can_blf的LegacyCANSpec用input_paths（只有一个文件时为它的path）。
    """
    config=source.config
    inputs=getattr(config,'inputs',None)
    if inputs is not None:
        return tuple(item.path for item in inputs)
    return tuple(getattr(config,'input_paths',None) or (config.path,))


def _scope(raw,path,windows,*,allow_all=False):
    """核会话或单个显式窗口引用。参数: raw/path/windows。返回: (scope,window)。异常: 配置错。
    """
    scope=choice_at(raw.get('scope','session'),('session','segments'),path+'.scope')
    window=raw.get('window')
    if scope=='session' and window is not None:
        raise PlanValidationError(path+'.window','a session scope cannot also name a window')
    if scope=='segments' and not (allow_all and 'window' not in raw):
        window=text_at(window,path+'.window',identifier=True)
        if window not in {item.window_id for item in windows}:
            raise PlanValidationError(path+'.window','unknown window: '+window)
    return scope,window


def _grid(raw,path):
    """解析显式单位的全局网格。参数: raw/path。返回: period/origin/max_gap整数ns。异常: 时间错。
    """
    return (duration_at(raw['period'],path+'.period',positive=True),
        coordinate_at(raw.get('origin','0s'),path+'.origin'),duration_at(raw['max_gap'],path+'.max_gap',positive=True))


def _signal_grid_driver(definitions,sources,continuous,driver,path):
    """同一信号网格使用一个明确DBC周期；多报文不能擅自选最快周期。

    参数: 有限定义/来源/连续量/可选驱动/路径。返回: 唯一原始别名。异常: 类型/格式/歧义。
    """
    from ..sources.can_spec import can_field_from_key
    source_types={source.name:source.source_type for source in sources}
    candidates={}
    for name in continuous:
        definition=definitions[name]
        if source_types[definition.source] not in CAN_SOURCES:
            raise PlanValidationError(path+'.resampling.period','a decoded signal table cannot use the DBC period')
        field=can_field_from_key(definition.field)
        candidates.setdefault((definition.source,field.channel,field.frame_id,field.is_extended,field.is_fd),name)
    if driver is not None:
        if type(driver) is not str or driver not in continuous:
            raise PlanValidationError(path+'.resampling.period.driver','the driver must be one of the continuous source signals of this export')
    elif len(candidates)!=1:
        raise PlanValidationError(path+'.resampling.period.driver','with several frame periods, name the driver signal')
    else:
        driver=next(iter(candidates.values()))
    # 驱动信号是位段信号时周期取它声明的period（BIT-SIGNAL-01）；没有声明就在这里报错。
    from .intervals import _require_bit_period
    _require_bit_period(definitions[driver],path+'.resampling.period')
    return driver


def parse_signal_output(value,signals,windows,*,sources=(),name: str = 'signal_csv'):
    """核显式信号选择及连续量分类。参数: value、当前信号/窗口；name (str): signal_csv或signal_mf4。返回: SignalCSVOutput或None。异常: 定位配置错。
    """
    if value is None:
        return None
    path='$.outputs.'+name
    raw=object_at(value,path,('signals',),('scope','window','resampling'))
    names=tuple(array_at(raw['signals'],path+'.signals'))
    definitions={s.definition.name:s.definition for s in signals}
    if any(type(n) is not str or n not in definitions for n in names):
        raise PlanValidationError(path+'.signals','exported signals must be defined source signal names')
    grid=None;driver=None
    if raw.get('resampling') is not None:
        res=object_at(raw['resampling'],path+'.resampling',('continuous','period','max_gap'),('origin',))
        continuous=tuple(array_at(res['continuous'],path+'.resampling.continuous'))
        if any(type(n) is not str or n not in definitions or definitions[n].dtype not in
                (SignalDType.FLOAT64,SignalDType.INT64,SignalDType.UINT64) for n in continuous):
            raise PlanValidationError(path+'.resampling.continuous','continuous values must be defined numeric signals; states and enums cannot be interpolated')
        if type(res['period']) is dict:
            period_choice=object_at(res['period'],path+'.resampling.period',('mode',),('driver',))
            if 'driver' in period_choice and type(period_choice['driver']) is not str:
                raise PlanValidationError(path+'.resampling.period.driver','driver must be a signal name')
            if period_choice['mode']!='dbc':raise PlanValidationError(path+'.resampling.period.mode','a grid object needs dbc; a fixed period is a number with a unit')
            driver=_signal_grid_driver(definitions,sources,continuous,period_choice.get('driver'),path)
            period=None
            origin=coordinate_at(res.get('origin','0s'),path+'.resampling.origin')
            gap=duration_at(res['max_gap'],path+'.resampling.max_gap',positive=True)
        else:
            period,origin,gap=_grid(res,path+'.resampling')
        grid=model_at(SignalGridSpec,path+'.resampling',continuous,period,origin,gap)
    spec=model_at(SignalCSVExportSpec,path,names,grid)
    scope,window=_scope(raw,path,windows)
    return SignalCSVOutput(spec,scope,window,driver)


def parse_report_output(value: object, signals: tuple, derived: tuple, transforms: tuple) -> tuple:
    """核outputs.html_report：true、false，或写成一段说明报告里的曲线怎样画（HTML-REPORT-01/E5）。

    参数:
        value (object): 配置里的原值；没有写时由调用方给True。
        signals (tuple): 已编译的信号（SignalPlan）。
        derived (tuple): 派生量定义（DerivedDefinition），只用来说明为什么不能画。
        transforms (tuple): 信号处理（TemporalTransformPlan），同上。
    返回: (要不要写报告, HTMLReportOptions)；写成一段就是要写。异常: PlanValidationError为写法不对，或extra_signals里的名字不是signals里定义的信号。
    """
    from .models import HTMLReportOptions
    path = '$.outputs.html_report'
    if type(value) is not dict:
        return choice_at(value, (True, False), path), HTMLReportOptions()
    raw, defaults = object_at(value, path, (), ('curves', 'extra_signals', 'pre', 'post')), HTMLReportOptions()
    names, defined = tuple(array_at(raw.get('extra_signals', []), path + '.extra_signals')), [item.definition.name for item in signals]
    for index, name in enumerate(names):
        if type(name) is str and name in defined:
            continue
        kind = 'a derived signal' if any(item.name == name for item in derived) else 'the result of a transform' if any(item.name == name for item in transforms) else None
        raise PlanValidationError(f'{path}.extra_signals[{index}]', f'{name} is {kind}; the report draws only signals that are defined under signals' if kind else
                                  f'{name} is not defined under signals', hint='available: ' + (', '.join(defined) or 'none, no signals are defined'))
    return True, HTMLReportOptions(choice_at(raw.get('curves', defaults.curves), (True, False), path + '.curves'), tuple(dict.fromkeys(names)),
                                   duration_at(raw['pre'], path + '.pre') if 'pre' in raw else defaults.pre_ns, duration_at(raw['post'], path + '.post') if 'post' in raw else defaults.post_ns)


def _require_frame_direction(source):
    """只有原帧导出/重建需要收发方向；分析可保留未知方向。"""
    if source.source_type == 'raw_can_csv' and any(
            'is_rx' not in item.layout.fields for item in source.config.inputs):
        raise PlanValidationError('$.outputs.can_frames',
            'raw frame export or rebuild needs the direction: give is_rx in the CSV field mapping (a normal analysis can leave it out)')


def _blf_only(source: object) -> bool:
    """判断来源是否只含BLF文件。参数: source为SourcePlan。返回: bool。异常: 无；不读取文件。"""
    if source.source_type=='can_blf':
        return True
    inputs=getattr(source.config,'inputs',())
    return bool(inputs) and all(item.path.suffix.lower()=='.blf' for item in inputs)


def parse_frame_output(value,sources,windows,*,signals: tuple = (),rules: tuple = (),base: 'Path | None' = None,memory_budget_bytes: 'int | None' = None,
                       bindings: 'DeclarationBindings | None' = None,derived: tuple = ()):
    """核帧来源、日期、可选重建规则与按信号改写。

    参数: value为outputs.can_frames的原值；sources、windows为当前来源与窗口；
        signals (tuple): 已编译的信号（SignalPlan），改写里写signal时用；rules (tuple): 已编译的规则，改写里写when时用；
        base (Path | None): 取值文件（edits的table）相对路径的基准目录，None为当前目录；
        memory_budget_bytes (int | None): 取值文件的点计入的内存额度，None为省略execution.memory_budget_bytes时的额度（CAN-TOOLS-04/D1）；
        bindings (DeclarationBindings | None): 名称与来源的声明，改写里写from时用（CAN-TOOLS-04/D2）；derived (tuple): 派生量定义（DerivedDefinition），同上。
    返回: CANFramesOutput或None。异常: 定位配置错。
    """
    if value is None:
        return None
    path='$.outputs.can_frames'
    raw=object_at(value,path,('format',),('source','scope','window','resampling','output_offset',
        'source_time_reference','capture_date','timezone_offset_minutes','split','name','filter',
        'edits','fix_counter_checksum','protection'))
    # 按报文ID与通道筛选（CAN-TOOLS-01）：写了才筛选；写法与报错见results.frame_filter.parse_frame_filter。
    from ..results.frame_filter import parse_frame_filter
    frame_filter=parse_frame_filter(raw.get('filter'),path+'.filter')
    # split省略时为false（合成一个文件，FRAME-CONVERT-01改回）；填写时只接受true、false，显式null不悄悄取得默认。
    if 'split' in raw and type(raw['split']) is not bool:
        raise PlanValidationError(path+'.split','must be true or false; leave it out to merge into one file')
    split=raw.get('split',False)
    # 报文文件名由用户给（FRAME-CONVERT-01），没有默认名。
    if 'name' not in raw:
        raise PlanValidationError(path+'.name','frame export needs name: the output file name without extension, for example name: charge_session; '+HINT,'missing_field')
    from .input_defaults import source_reference
    source=source_reference(raw,sources,path,can_only=True)
    declared=next((s for s in sources if s.name==source),None)
    if declared is None or declared.source_type not in CAN_SOURCES:
        raise PlanValidationError(path+'.source','frame export needs a supported CAN source')
    _require_frame_direction(declared)
    absolute=declared.config.timebase.time_type.value=='absolute'
    # ASC/BLF按读取到的日期自动决定；原始CSV的绝对时间是UTC秒数，没有日期参照，沿用epoch依据。
    reference=choice_at(raw.get('source_time_reference','epoch' if absolute and declared.source_type=='raw_can_csv' else 'auto'),
        ('auto','relative','epoch'),path+'.source_time_reference')
    # 来源记录时钟的时区：ASC/BLF的absolute声明时区；原始CSV绝对时间是UTC；relative未知。
    source_zone=None
    if absolute:
        source_zone=0 if declared.source_type=='raw_can_csv' else fixed_zone_minutes(declared.timezone_text,'$.sources.time.timezone')
    # 纯BLF文件头已带日期，capture_date只会把日期加两遍；文件头无效的文件应写逐文件start。
    if raw.get('capture_date') is not None and reference!='relative' and _blf_only(declared):
        raise PlanValidationError(path+'.capture_date','the BLF file header already has a date, so capture_date cannot be written; to shift all times use output_offset, and if the header is wrong write start for the file in its paths item')
    # 原始报文CSV的相对时间没有日期参照，这一点不用读文件就知道：写BLF又没给采集日期时在这里就报错，
    # 不等读完全部文件（BUG-EXPORT-001）。ASC有没有日期要读到文件头才知道，仍由写出一侧判断。
    if (raw['format'] in ('blf','mf4') and declared.source_type=='raw_can_csv' and not absolute and reference=='auto'
            and raw.get('capture_date') is None):
        raise PlanValidationError(path+'.capture_date',f"The source has no date, so {raw['format'].upper()} export needs capture_date; or write start for the file in its paths item")
    # csv只由直接导出写出：不能重采样（其余条件在运行开始时核对，见execution.record_exports）。
    if raw['format']=='csv' and raw.get('resampling') is not None:
        raise PlanValidationError(path+'.resampling','csv export does not support resampling; export asc or blf to resample')
    spec=model_at(FrameExportSpec,path,choice_at(raw['format'],FORMATS,path+'.format'),
        coordinate_at(raw.get('output_offset','0s'),path+'.output_offset'),reference,
        raw.get('capture_date'),raw.get('timezone_offset_minutes'),source_zone,split,raw['name'],frame_filter)
    scope,window=_scope(raw,path,windows,allow_all=True)
    # 运行前就核对文件名（占位符、重名、过长），不等读完文件才失败。
    try:
        check_frame_names(spec,declared,scope,windows)
    except ValueError as error:
        raise PlanValidationError(path+'.name',str(error)) from error
    grid=None; rebuild=[]
    if raw.get('resampling') is not None:
        # 报文重采样要按DBC重写信号：来源没有DBC时报错（FRAME-CONVERT-01）。
        from .inputs import require_dbc
        require_dbc(sources,source,'frame resampling (outputs.can_frames.resampling)')
        res=object_at(raw['resampling'],path+'.resampling',('period','max_gap','messages'),
            ('origin','unknown_policy','max_distance'))
        if type(res['period']) is dict:
            choice=object_at(res['period'],path+'.resampling.period',('mode',),())
            if (choice['mode']!='dbc'):
                raise PlanValidationError(path+'.resampling.period','to resample by each frame\'s DBC period, period.mode must be dbc')
            period=None
            origin=coordinate_at(res.get('origin','0s'),path+'.resampling.origin')
            gap=duration_at(res['max_gap'],path+'.resampling.max_gap',positive=True)
        else:
            period,origin,gap=_grid(res,path+'.resampling')
        distance=duration_at(res['max_distance'],path+'.resampling.max_distance',positive=False) if 'max_distance' in res else None
        grid=model_at(FrameGridSpec,path+'.resampling',period,origin,gap,res.get('unknown_policy','passthrough'),distance)
        for index,item in enumerate(array_at(res['messages'],path+'.resampling.messages')):
            where=f'{path}.resampling.messages[{index}]'
            item=object_at(item,where,('frame_id','continuous'),('channel','is_extended','is_fd','protected','same_time_policy'))
            # 省略表示自动识别；显式null不能悄悄取得默认行为。
            for flag in ('is_extended','is_fd'):
                if flag in item and type(item[flag]) is not bool:
                    raise PlanValidationError(where+'.'+flag,'must be true or false; leave it out to detect it automatically')
            from .channels import channel_index
            channel = channel_index(item['channel'],where+'.channel') if 'channel' in item else declared.config.channel
            rule=model_at(FrameRebuildRule,where,channel,item['frame_id'],
                tuple(array_at(item['continuous'],where+'.continuous')),item.get('is_extended'),item.get('is_fd'),
                tuple(array_at(item.get('protected',[]),where+'.protected')),item.get('same_time_policy','error'))
            if rule.channel!=declared.config.channel:
                raise PlanValidationError(where+'.channel','the rebuild rule channel must match the DBC channel of the source')
            rebuild.append(rule)
        identities=[(r.channel,r.frame_id,r.is_extended,r.is_fd) for r in rebuild]
        if len(rebuild)>4096 or len(set(identities))!=len(rebuild):
            raise PlanValidationError(path+'.resampling.messages','duplicate frame rules, or more than 4096')
        if not rebuild and grid.unknown_policy!='nearest':
            raise PlanValidationError(path+'.resampling.messages','a rebuild needs a frame list or a nearest-neighbour policy for unknown frames')
        # 筛选作用于写出的全部报文（含重建的）：要重建的报文被筛掉时重建白做，属于配置自相矛盾，运行前报出（CAN-TOOLS-01）。
        if frame_filter is not None:
            for index,rule in enumerate(rebuild):
                # 规则里的通道是内部编号（从0起），筛选条件的通道从1起。
                kept_channel=not frame_filter.channels or rule.channel is None or rule.channel+1 in frame_filter.channels
                inside=lambda ranges: any(low<=rule.frame_id<=high for low,high in ranges)
                if not kept_channel or frame_filter.ids and not inside(frame_filter.ids) or inside(frame_filter.exclude_ids):
                    raise PlanValidationError(f'{path}.resampling.messages[{index}]',
                        f'frame 0x{rule.frame_id:X} to rebuild is removed by filter: let it through the filter, or delete it from resampling.messages')
    edits,fix,protection=_frame_edits(raw,path,declared,sources,signals,rules,windows,grid,base,memory_budget_bytes,bindings,derived)
    return CANFramesOutput(source,spec,scope,window,grid,tuple(rebuild),edits,fix,protection)


def _frame_edits(raw: dict, path: str, declared: 'SourcePlan', sources: tuple, signals: tuple, rules: tuple, windows: tuple,
                 grid: 'FrameGridSpec | None', base: 'Path | None', memory_budget_bytes: 'int | None', bindings: 'DeclarationBindings | None' = None,
                 derived: tuple = ()) -> tuple:
    """核对分析配置里的按信号改写（CAN-TOOLS-03/C2）。

    参数: raw (dict): outputs.can_frames的原对象；path (str): 它的位置；declared (SourcePlan): 导出报文的来源；
        sources (tuple): 全部来源；signals (tuple): 已编译的信号；rules (tuple): 已编译的规则；windows (tuple): 窗口；
        grid (FrameGridSpec | None): 报文重采样的设置；base (Path | None): 取值文件相对路径的基准目录；
        memory_budget_bytes (int | None): 取值文件的点计入的内存额度，None为省略时的额度；
        bindings (DeclarationBindings | None): 名称与来源的声明；derived (tuple): 派生量定义（DerivedDefinition）。两者供from编译名字（CAN-TOOLS-04/D2）。
    返回: (EditRequest元组, fix_counter_checksum或None, results.frame_protection.ProtectionSet或None)；没写edits时为((), None, None)；
        没打开校正时第三项为None。
    异常: PlanValidationError为没写edits却写了fix_counter_checksum或protection、与resampling同写、
        DBC读不了、改写的写法不对（见results.frame_edit.read_edits）、校正的写法不对（见results.frame_protection.read_protection）。
    做法: 来源的DBC按计划编译的同一次加载取得（AnalysisPlan.from_dict期间同一份DBC只加载一次，AGENTS 8.4.2）。取值文件（table）是配置的一部分，
        在这里读；不读报文文件。
    """
    for key in ('fix_counter_checksum','protection'):
        # 校正只用于改写（决定第15项）：没写edits时写了这两项（包括写false）都报错。
        if key in raw and 'edits' not in raw:
            raise PlanValidationError(f'{path}.{key}',f'{key} is only used when signals are edited ({path}.edits), and this config has no edits',
                                      hint=f'delete {key}, or write edits')
    if 'edits' not in raw:
        return (),None,None
    if grid is not None:
        raise PlanValidationError(path+'.edits','edits cannot be combined with resampling: editing rebuilt frames is not defined',
                                  hint='export the frames without resampling to edit them, or remove edits')
    fix=raw.get('fix_counter_checksum')
    if 'fix_counter_checksum' in raw and type(fix) is not bool:
        raise PlanValidationError(path+'.fix_counter_checksum','must be true or false')
    from pathlib import Path
    from .frame_signals import DbcChannels, load_dbc_channels
    from ..results.frame_edit import EditContext, read_edits
    index=next(number for number,item in enumerate(sources) if item.name==declared.name)
    where=f'$.sources[{index}].dbc_by_channel'
    config=declared.config
    dbc_path=getattr(config,'dbc_path',None)
    channel=getattr(config,'channel',None)
    if dbc_path is not None and channel is not None:
        dbcs=load_dbc_channels({str(channel+1):str(dbc_path)},Path(dbc_path).parent,where)
    else:
        dbcs=DbcChannels((),where)

    def value(name: str, place: str) -> 'StaticExpression':
        """把from写的名字编译成与规则、计算项相同的表达式，并核对它的来源与导出报文的来源有共同的时间基准。

        参数: name (str): 信号或派生量的名字；place (str): from在配置里的位置。返回: StaticExpression。
        异常: PlanValidationError为表达式不合法，或两个来源的时间对不上（没有共同起点，也不都是绝对时间）。
        信号按它自己的单位取值：不写单位时表达式会先换成规范单位（km/h换成m/s），再换回来平白多出舍入误差。派生量照它自己的声明。
        """
        from .nodes import expression_at
        definition=context.signals.get(name)
        unit=None if definition is None or definition.unit in ('1','unknown') else definition.unit
        expression=expression_at(name,place,bindings,derived,unit=unit)
        model_at(bindings.require_synchronized,place,expression.dependencies,(declared.name,))
        return expression
    context=EditContext(declared.name,{item.definition.name:item.definition for item in signals},
                        tuple(rule.rule_id for rule in rules),tuple(window.window_id for window in windows),
                        tuple(item.name for item in derived),value)
    from ..results.budget import ResourceBudget
    budget=ResourceBudget() if memory_budget_bytes is None else ResourceBudget(memory_budget_bytes)
    edits=read_edits(raw['edits'],path+'.edits',dbcs,context,base,budget)
    # 计数器与校验码的校正（C3）：与转换配置同一套检查；没打开时为None。
    from ..results.frame_protection import read_protection
    return edits,fix,read_protection(raw.get('protection'),path,dbcs,fix,edits,'protection' in raw)
