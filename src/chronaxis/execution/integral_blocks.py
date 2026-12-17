"""并行积分的冻结任务与有界二进制块；只恢复列出的数值模型。

面积以网络序float64传输，不求和、不转换单位。首尾同刻组保留定宽原值、
质量和序号；精确时间使用Decimal元组，避免十进制上下文影响文件顺序检查。
任务只包含声明、表达式文本及必要积分字段，不传可调用对象或任意Python对象。

两种包：P5I1是concatenate面积包（mode为terms）；P5G1是time_order组点包
（mode为points，PERF-P5-ORDER-01 A2合同）。P5G1把文件事实放在事件之前，
主进程收包时用decode_points_prefix只读到事实为止，归并读回时才用
decode_points完整解码一次事件。
"""
from dataclasses import dataclass
from decimal import Decimal
import struct

from .._control_models import extract, keys, native, pack_signal, restore_signal

# 单包含包头最多512KiB；预约8MiB覆盖同时存在的编码及展开对象，不代表进程RSS上限。
WIRE_LIMIT = 524288
BLOCK_RAM = 8 * 1048576
MAX_EVENTS = 128  # 单包最多128个边界或面积事件，避免以文件总长度扩大队列。
MODEL_LIMIT = BLOCK_RAM // 2  # 单包模型展开最多4MiB，剩余预约供编码和临时副本使用。
_HEAD = struct.Struct('!4sI')  # 网络序：4字节协议标志和4字节正文长度。
_U32 = struct.Struct('!I')  # 事件、列或字符数量使用无符号32位整数。
_F64 = struct.Struct('!d')  # 原面积按网络序float64传输，不在传输层换算或求和。
# 固定字段白名单限制重建范围；新增运行能力必须明确更新对应编解码。
_SPECS = ('calculation_id','operation','partial_policy','output_unit','scope',
          'minimum_coverage','config_version','ddof','q')
_BINDING = ('source','channel','frame_id','extended','fd','dbc_fd')
# 两种包共用同一组文件事实；frame_identity为本文件目标帧实际的（扩展帧, FD），父进程据此跨文件核对帧型（BUG-P5-005）。
_FACTS = ('count','first_ns','last_ns','decode_calls','first_order_time','last_order_time','compatibility_fields',
          'frame_identity','anchor_ns','anchor_fraction')  # 末两项为文件日期参照，只用于分卷交界回退说明。
_TASK = ('definitions','bindings','expressions','specs','binding','session_id','derived','domain','batch_intervals',
         'step_ns','mode')  # step_ns为None（实际间隔）或固定间隔正纳秒，与父积分器一致；mode见TASK_MODES。
TASK_MODES = ('terms','points')  # terms为concatenate文件面积；points为time_order同刻组点。
MAX_POINTS = 2048  # 单个组点包最多2048个事件，与字节和展开上限共同决定何时封包。
POINT_MESSAGE_LIMIT = 262144  # 延迟错误原文UTF-8最多256KiB；更长时按读取段错误处理，不截断。
# 延迟错误只允许这四种内建类型，按固定序号编码；不按远端名字导入类，子类也不算。
DEFERRED_KINDS = (ValueError, TypeError, OverflowError, ZeroDivisionError)
_POINT_FACTS = _FACTS  # 组点包与面积包的事实字段相同，只是位置在事件之前。


def _timebase(value):
    """展开固定时基。参数: value为TimebaseSpec。返回: dict。异常: 非法模型时AttributeError。"""
    return dict(timebase_id=value.timebase_id,time_type=value.time_type.value,origin=value.origin)


def _restore_timebase(value):
    """恢复固定时基。参数: value为原生dict。返回: TimebaseSpec。异常: 字段或枚举错误时ValueError，原构造错误继续传播。"""
    from ..core.models import TimebaseSpec
    from ..core.types import TimeType
    value=dict(keys(value,('timebase_id','time_type','origin')))
    value['time_type']=TimeType(value['time_type'])
    return TimebaseSpec(**value)


def _interval(value):
    """展开可空请求范围。参数: value为Interval或None。返回: list[int]或None，依次为起止纳秒。异常: 非法模型时AttributeError。"""
    return None if value is None else [value.start_ns,value.end_ns]


def _restore_interval(value):
    """恢复可空范围。参数: value为两元素list或None。返回: Interval或None。异常: 结构错误时ValueError，原时间类型或范围错误继续传播。"""
    from ..core.models import Interval
    if value is None:return None
    if type(value) is not list or len(value)!=2:raise ValueError('Invalid integral request range')
    return Interval(*value)


def pack_task(definitions, expressions, specs, binding, session_id, *, derived=(), domain=None, batch_intervals=64,
              step_ns=None, mode='terms'):
    """展开已验证数值任务，不读取文件。

    参数: definitions、expressions、specs为同序的SignalDefinition、StaticExpression和CalculationDefinition tuple；
        binding为SameFrameBinding，session_id为会话名；derived为原派生声明tuple，默认空；
        domain为Interval或None；batch_intervals为1至64的区间数上限，默认64；
        step_ns为None（实际间隔）或固定间隔正纳秒，工作进程按它计算面积；
        mode为'terms'（文件面积，默认）或'points'（同刻组点，只归一化和分组，不求值）。
    返回: dict，只含固定JSON原生值，不包含可调用对象。
    异常: 非支持绑定、声明不一致、块上限或模式非法时ValueError；原模型展开错误继续传播。
    """
    from ..core.declarations import DeclarationBindings
    if not expressions or len(expressions)!=len(specs):raise ValueError('The number of integral expressions does not match the calculations')
    bindings=expressions[0].bindings
    if (type(bindings) is not DeclarationBindings or bindings.extensions is not None
            or bindings.lookups or bindings.temporal_inputs
            or any(item.bindings!=bindings for item in expressions)):
        raise ValueError('Parallel integration needs shared simple bindings')
    sources=[dict(name=item.name,timebase=_timebase(item.timebase),input_identity=item.input_identity,
                  offset_ns=item.offset_ns) for item in bindings.sources]
    sync=[dict(source=item.source,analysis_timebase=_timebase(item.analysis_timebase),evidence=item.evidence)
          for item in bindings.synchronization]
    declared=dict(session_id=bindings.session_id,timebase=_timebase(bindings.timebase),domain=_interval(bindings.domain),
                  sources=sources,signals=[pack_signal(item) for item in bindings.signals],
                  derived_names=list(bindings.derived_names),synchronization=sync,config_version=bindings.config_version,
                  identity=bindings.identity)
    task=native(dict(definitions=[pack_signal(item) for item in definitions],bindings=declared,
        expressions=[dict(text=item.text,unit=item.root.unit) for item in expressions],
        specs=[dict(**extract(item,_SPECS),window=_interval(item.window)) for item in specs],
        binding=extract(binding,_BINDING),session_id=session_id,
        derived=[extract(item,('name','expr','unit')) for item in derived],domain=_interval(domain),
        batch_intervals=batch_intervals,step_ns=step_ns,mode=mode))
    check_task(task)
    return task


def check_task(task):
    """核冻结任务外形及数量，拒绝额外指令。参数: 固定dict。返回: None。异常: ValueError。"""
    keys(task,_TASK)
    for name in ('definitions','expressions','specs','derived'):
        if type(task[name]) is not list or len(task[name])>4096:raise ValueError('Invalid integral task list: '+name)
    if not task['definitions'] or not task['expressions'] or len(task['specs'])!=len(task['expressions']):
        raise ValueError('The integral task is empty or the calculation count does not match')
    if type(task['batch_intervals']) is not int or not 1<=task['batch_intervals']<=64:
        raise ValueError('An integral block needs 1 to 64 ranges')
    # 间隔只能是null或int64范围内正整数；不接受浮点、布尔或零，防止工作进程按错误间隔算面积。
    step=task['step_ns']
    if step is not None and (type(step) is not int or not 0<step<=(1<<63)-1):
        raise ValueError('The integral task interval must be null or positive integer nanoseconds in the int64 range')
    # 模式决定工作进程构造面积生成器还是组点生成器；缺省或未知值不能静默当作面积模式。
    if type(task['mode']) is not str or task['mode'] not in TASK_MODES:
        raise ValueError('The integral task mode must be terms or points')
    if type(task['session_id']) is not str:raise ValueError('The integral session must be text')
    keys(task['binding'],_BINDING)
    keys(task['bindings'],('session_id','timebase','domain','sources','signals','derived_names',
                           'synchronization','config_version','identity'))
    for name in ('sources','signals','derived_names','synchronization'):
        value=task['bindings'][name]
        if type(value) is not list or len(value)>4096:raise ValueError('Invalid integral binding list')
    for value in task['expressions']:
        keys(value,('text','unit'))
        if any(type(item) is not str for item in value.values()):raise ValueError('Integral expressions must be text')
    for value in task['specs']:
        keys(value,(*_SPECS,'window'))
        if value['operation']!='integral' or value['scope']!='session':raise ValueError('Integral tasks only support session integrals')
    for value in task['derived']:keys(value,('name','expr','unit'))


def restore_task(task):
    """仅通过明确构造器重建数值任务，并核原声明身份。

    参数: task为pack_task产生的原生dict。返回: dict[str, object]，供FileIntegralTerms或FileGroupPoints
        构造时展开；不含mode，模式另由task_mode读取。
    异常: 固定字段或声明身份不一致时ValueError；原类型、表达式和声明构造错误继续传播。
    此处不加载DBC和报文文件。
    """
    from ..core.binding import SynchronizationEvidence
    from ..core.calculations import CalculationDefinition
    from ..core.declarations import DeclarationBindings, DeclaredSource
    from ..core.expression import DerivedDefinition, validate_expression
    from .same_frame_integrals import SameFrameBinding
    check_task(task)
    data=task['bindings']
    sources=[]
    for source in data['sources']:
        keys(source,('name','timebase','input_identity','offset_ns'))
        sources.append(DeclaredSource(source['name'],_restore_timebase(source['timebase']),source['input_identity'],source['offset_ns']))
    sync=[]
    for item in data['synchronization']:
        keys(item,('source','analysis_timebase','evidence'))
        sync.append(SynchronizationEvidence(item['source'],_restore_timebase(item['analysis_timebase']),item['evidence']))
    bindings=DeclarationBindings(data['session_id'],_restore_timebase(data['timebase']),_restore_interval(data['domain']),
        tuple(sources),tuple(restore_signal(item) for item in data['signals']),tuple(data['derived_names']),tuple(sync),
        config_version=data['config_version'])
    if bindings.identity!=data['identity'] or bindings.session_id!=task['session_id']:
        raise ValueError('The integral worker process declaration identity does not match')
    derived=tuple(DerivedDefinition(**item) for item in task['derived'])
    expressions=tuple(validate_expression(item['text'],bindings,derived=derived,unit=item['unit']) for item in task['expressions'])
    specs=tuple(CalculationDefinition(**{name:item[name] for name in _SPECS},window=_restore_interval(item['window']))
                for item in task['specs'])
    return dict(definitions=tuple(restore_signal(item) for item in task['definitions']),expressions=expressions,
        specs=specs,binding=SameFrameBinding(**task['binding']),session_id=task['session_id'],derived=derived,
        domain=_restore_interval(task['domain']),batch_intervals=task['batch_intervals'],step_ns=task['step_ns'])


def task_mode(task):
    """读取已核任务的工作模式。

    参数: task为pack_task产生的原生dict。返回: str，'terms'或'points'。
    异常: 任务外形或模式非法时ValueError，与check_task相同；不重建声明。
    """
    check_task(task)
    return task['mode']


@dataclass(frozen=True)
class IntegralPacket:
    """一个已核验数据块；eof标明数据终点，完整资源释放另等finished控制确认。"""
    file_index: int  # 原来源声明中的零起文件序号，不按worker完成先后重排。
    number: int  # 当前文件从0递增的块序号。
    events: tuple  # 固定首组、面积列、末组或异常前缀边界事件。
    eof: bool  # 原帧读尽且读取器/数值owner已关闭；块工作区仍待发送完成后释放。
    facts: dict  # 同次原帧计数、实际首末范围、精确顺序时间及必要帧型提示。


class IntegralBlockError(ValueError):
    """面积块格式、长度或展开量不满足固定协议。"""


def event_cost(event):
    """按固定字段计算事件的保守传输/展开上界，不遍历每个面积值。

    参数: event为首组、面积块、末组或已关闭边界事件。
    返回: tuple[int, int]，依次为保守编码字节数及模型展开字节数，不含整包事实。
    异常: 不支持事件时IntegralBlockError；只用于有界分块，不代替解码校验。
    """
    from .file_integral_terms import FileIntegralHead, IntegralTermsChunk, FileIntegralTail, FileIntegralFrontier
    if type(event) is IntegralTermsChunk:
        return (42+sum(58+9*len(column.areas) for column in event.columns),
                512+sum(512+48*len(column.areas) for column in event.columns))
    if type(event) is FileIntegralFrontier:return 19,256
    if type(event) in (FileIntegralHead,FileIntegralTail):
        group=event.group
        return _group_cost(len(group.first_values)) if group is not None else (3,512)
    raise IntegralBlockError('Unknown integral block event')


def _group_cost(count):
    """按最大整数编码估算首尾边界。

    参数: count为已验证的非负字段数int。
    返回: tuple[int, int]，依次为保守编码和模型展开字节数。异常: 合法内部计数不抛业务异常。
    """
    return 95+96*count,512+832*count


def _compatibility_cost(names):
    """按UTF-8长度估算兼容提示图。

    参数: names为规范字段键str的可迭代对象。
    返回: tuple[int, int]，依次为保守编码和模型展开字节数。
    异常: 字符不能编码时UnicodeEncodeError；非法内部类型错误继续传播。
    """
    sizes=tuple(len(name.encode('utf-8')) for name in names)
    return sum(5+size for size in sizes),sum(256+4*size for size in sizes)


def facts_cost(facts, cache):
    """估算固定事实的传输和展开，复用每批未变化的兼容字段图费用。

    参数: facts为同次读取的固定dict，含精确Decimal时间、compatibility_fields tuple及frame_identity；
        cache为本批dict[int, tuple[int, int]]，按兼容字段tuple的对象身份复用费用。
    返回: tuple[int, int]，依次为保守编码和模型展开字节数（帧型字段计3字节编码及64字节展开）。
    异常: 缺字段时KeyError；原时间类型或UTF-8编码错误继续传播。
    仅在形成事件或封包时调用，不逐帧扫描字段名。
    """
    fields=facts['compatibility_fields'];key=id(fields)
    if key not in cache:cache[key]=_compatibility_cost(name for name,_ in fields)
    # 帧型3字节；日期参照最多18字节整数加1字节标志，展开各留64字节。
    wire,model=cache[key];wire+=256+3+19;model+=1024+64+128
    for name in ('first_order_time','last_order_time'):
        value=facts[name]
        if value is not None:
            digits=len(value.as_tuple().digits);wire+=24+digits;model+=256+16*digits
    return wire,model


def boundary_supported(definitions):
    """判断声明的单个首尾边界及全部兼容提示能否进入既有有界包。

    参数: definitions为已验证SignalDefinition序列。
    返回: bool；False表示单个边界过宽，调用方在首帧前选择原执行路线。
    异常: 非法声明时AttributeError或TypeError，字段编码错误继续传播；不读取输入。
    时间和包头另留64KiB/1MiB，
        运行时仍按实际精确时间与事实长度封包，不截短或改成浮点时间。
    """
    wire,model=_group_cost(len(definitions))
    fields_wire,fields_model=_compatibility_cost(item.field for item in definitions)
    return wire+fields_wire+65536<=WIRE_LIMIT and model+fields_model+1048576<=MODEL_LIMIT


class _Writer:
    """在512KiB包长内构造固定字段；body只持有当前包的bytearray正文。"""
    def __init__(self):
        """初始化有限字节区。参数: 无。返回: None，构造编码器。异常: MemoryError。"""
        self.body=bytearray()
    def add(self,value):
        """追加片段前核上限。参数: bytes。返回: None。异常: IntegralBlockError。"""
        if len(self.body)+len(value)+8>WIRE_LIMIT:raise IntegralBlockError('An integral block is larger than 512 KiB')
        self.body.extend(value)
    def byte(self,value):
        """写uint8。参数: int。返回: None。异常: 范围或包长错误。"""
        self.add(bytes((value,)))
    def count(self,value):
        """写uint32数量。参数: int。返回: None。异常: 范围或包长错误。"""
        self.add(_U32.pack(value))
    def integer(self,value):
        """无损写有界整数。参数: int或None。返回: None。异常: 类型或长度错误。"""
        if value is None:self.byte(0);return
        if type(value) is not int:raise IntegralBlockError('Wrong integral integer type')
        width=max(1,(abs(value).bit_length()+7)//8)
        if width>16:raise IntegralBlockError('An integral integer has more than 128 bits')
        self.byte(1 if value>=0 else 2);self.byte(width);self.add(abs(value).to_bytes(width,'big'))
    def decimal(self,value):
        """写精确时间元组。参数: 有限Decimal或None。返回: None。异常: 类型/包长错误。"""
        self.byte(value is not None)
        if value is not None:
            if type(value) is not Decimal or not value.is_finite():raise IntegralBlockError('Integral order times must be finite Decimal values')
            sign,digits,exponent=value.as_tuple()
            self.byte(sign);self.integer(exponent);self.count(len(digits));self.add(bytes(digits))


class _Reader:
    """先检查数量再分配模型；data为借用包，position为字节游标，expansion为累计展开字节数。"""
    def __init__(self,packet,magic=b'P5I1'):
        """核包头。参数: packet为bytes；magic为期望的4字节协议标志，默认面积包P5I1。
        返回: None，构造解码器。异常: 格式、标志或长度错误时IntegralBlockError。
        """
        if type(packet) is not bytes or not 8<=len(packet)<=WIRE_LIMIT:raise IntegralBlockError('Invalid integral block length')
        found,size=_HEAD.unpack_from(packet)
        # 面积包与组点包标志不同，两种解码器互不接受对方的包，避免按错误格式展开。
        if found!=magic or size!=len(packet)-8:raise IntegralBlockError('The integral block version or length does not match')
        self.data=packet;self.position=8;self.expansion=0
    def take(self,size):
        """读取有限片段。参数: 非负int。返回: bytes。异常: 截断错误。"""
        if size<0 or self.position+size>len(self.data):raise IntegralBlockError('The integral block is cut off')
        start=self.position;self.position+=size;return self.data[start:self.position]
    def charge(self,size):
        """核模型展开费用。参数: size为非负int字节数。返回: None。异常: 超过MODEL_LIMIT时IntegralBlockError。"""
        self.expansion+=size
        if self.expansion>MODEL_LIMIT:raise IntegralBlockError('The expanded integral block is larger than 4 MiB')
    def byte(self):
        """读取uint8。参数: 无。返回: int。异常: 截断。"""
        return self.take(1)[0]
    def boolean(self):
        """读取精确bool。参数: 无。返回: bool。异常: 非0/1标志。"""
        value=self.byte()
        if value not in (0,1):raise IntegralBlockError('Invalid integral bool flag')
        return bool(value)
    def count(self,maximum=4096):
        """读取受限数量。参数: 最大条数。返回: int。异常: 超限或截断。"""
        value=_U32.unpack(self.take(4))[0]
        if value>maximum or value>len(self.data)-self.position:raise IntegralBlockError('Invalid integral block count')
        return value
    def integer(self):
        """恢复整数或None。参数: 无。返回: int|None。异常: 标记/长度错误。"""
        sign=self.byte()
        if sign==0:return None
        width=self.byte()
        if sign not in (1,2) or not 1<=width<=16:raise IntegralBlockError('Invalid integral integer encoding')
        value=int.from_bytes(self.take(width),'big')
        return value if sign==1 else -value
    def decimal(self):
        """恢复精确时间。参数: 无。返回: Decimal|None。异常: 数字或指数错误。"""
        if not self.boolean():return None
        sign=self.byte();exponent=self.integer();count=self.count(WIRE_LIMIT)
        if sign not in (0,1) or type(exponent) is not int or count<1:raise IntegralBlockError('Invalid integral time structure')
        self.charge(256+16*count)
        digits=tuple(self.take(count))
        if any(digit>9 for digit in digits):raise IntegralBlockError('Invalid integral time digits')
        return Decimal((sign,digits,exponent))


def _write_scalar(writer,value):
    """写规范数值。参数: 编码器、ScalarValue。返回: None。异常: 非支持值类型。"""
    from ..core.types import SignalDType as D
    if value.labels or value.code is not None or value.partial:raise IntegralBlockError('Integral boundaries cannot hold extension scalars')
    writer.byte((D.INT64,D.UINT64,D.FLOAT64).index(value.dtype));writer.byte(value.valid);writer.integer(int(value.quality))
    writer.byte(value.value is not None)
    if value.value is not None:
        if value.dtype is D.FLOAT64:writer.add(_F64.pack(value.value))
        else:writer.integer(value.value)


def _read_scalar(reader):
    """恢复规范数值。参数: 解码器。返回: ScalarValue。异常: 类型/质量/结构错误。"""
    from ..core.numeric import ScalarValue
    from ..core.types import SignalDType as D, QualityFlag as Q
    index=reader.byte()
    if index>2:raise IntegralBlockError('Invalid integral boundary dtype')
    dtype=(D.INT64,D.UINT64,D.FLOAT64)[index]
    valid=reader.boolean();quality=reader.integer();present=reader.boolean()
    value=(_F64.unpack(reader.take(8))[0] if dtype is D.FLOAT64 else reader.integer()) if present else None
    reader.charge(384)
    return ScalarValue(value,dtype,valid,Q(quality))


def _write_group(writer,group):
    """写同刻边界摘要。参数: 编码器、固定group。返回: None。异常: 包长或字段错误。"""
    for name in ('time_ns','first_sequence','last_sequence','count'):writer.integer(getattr(group,name))
    writer.count(len(group.first_values))
    for values in (group.first_values,group.last_values):
        for value in values:_write_scalar(writer,value)
    for value in group.first_conflicts:writer.integer(value)


def _read_group(reader):
    """恢复同刻边界摘要。参数: 解码器。返回: SameTimeGroupSummary。异常: 固定模型错误。"""
    from .file_integral_terms import SameTimeGroupSummary
    coordinates=tuple(reader.integer() for _ in range(4));count=reader.count()
    reader.charge(512+count*64)
    first=tuple(_read_scalar(reader) for _ in range(count));last=tuple(_read_scalar(reader) for _ in range(count))
    conflicts=tuple(reader.integer() for _ in range(count))
    return SameTimeGroupSummary(*coordinates,first,last,conflicts)


def encode_packet(file_index,number,events,eof,facts):
    """编码一个面积事件块，不改变浮点位型或事件顺序。

    参数: file_index和number为非负文件/块号；events为固定事件tuple；
        eof为本文件数据终点bool，facts为同次读取事实dict。
    返回: bytes，含包头最多512KiB；不会把文件面积先累计成部分和。
    异常: 未支持事件或超限时IntegralBlockError；字段、编码及struct原错误继续传播。
    """
    from .file_integral_terms import FileIntegralHead, IntegralTermsChunk, FileIntegralTail, FileIntegralFrontier
    writer=_Writer();writer.integer(file_index);writer.integer(number);writer.byte(eof);writer.count(len(events))
    for event in events:
        if type(event) is FileIntegralHead:
            writer.byte(0);_write_group(writer,event.group);writer.integer(event.next_time_ns)
        elif type(event) is IntegralTermsChunk:
            writer.byte(1);writer.integer(event.left_ns);writer.integer(event.right_ns);writer.byte(event.right_closed);writer.count(len(event.columns))
            for column in event.columns:
                writer.count(len(column.areas))
                if len(column.areas)!=len(column.valid):raise IntegralBlockError('Integral areas and masks have different lengths')
                for value in column.areas:writer.add(_F64.pack(value))
                writer.add(bytes(column.valid))
                for value in (column.covered_ns,column.valid_ns,int(column.quality)):writer.integer(value)
        elif type(event) is FileIntegralTail:
            writer.byte(2);writer.byte(event.group is not None)
            if event.group is not None:_write_group(writer,event.group)
            writer.byte(event.same_as_head)
        elif type(event) is FileIntegralFrontier:
            writer.byte(3);writer.integer(event.time_ns)
        else:raise IntegralBlockError('Unknown integral block event')
    _write_facts(writer,facts)
    return _HEAD.pack(b'P5I1',len(writer.body))+writer.body


def decode_packet(packet):
    """恢复一个固定事件块，并核完整消费与有界模型。

    参数: packet为encode_packet产生的bytes。返回: IntegralPacket，保留事件顺序和精确时间。
    异常: 截断、非法计数/事件或展开超限时IntegralBlockError；非法UTF-8及固定模型构造错误继续传播。
    只重建列出的模型，不加载任意类。
    """
    from math import isfinite
    from ..core.types import QualityFlag as Q
    from .file_integral_terms import FileIntegralHead, IntegralTermsChunk, FileIntegralTail, IntegralColumnTerms, FileIntegralFrontier
    reader=_Reader(packet);index=reader.integer();number=reader.integer();eof=reader.boolean()
    if any(type(value) is not int or value<0 for value in (index,number)):raise IntegralBlockError('Invalid integral file or block number')
    events=[]
    for _ in range(reader.count(MAX_EVENTS)):
        kind=reader.byte()
        if kind==0:events.append(FileIntegralHead(_read_group(reader),reader.integer()))
        elif kind==1:
            left=reader.integer();right=reader.integer();right_closed=reader.boolean();columns=[]
            for _ in range(reader.count()):
                size=reader.count(64);reader.charge(512+size*48)
                areas=tuple(_F64.unpack(reader.take(8))[0] for _ in range(size))
                valid=tuple(reader.boolean() for _ in range(size))
                covered=reader.integer();valid_ns=reader.integer();quality=reader.integer()
                if any(not isfinite(value) for value in areas):raise IntegralBlockError('Integral areas must be finite float64')
                columns.append(IntegralColumnTerms(areas,valid,covered,valid_ns,Q(quality)))
            events.append(IntegralTermsChunk(left,right,tuple(columns),right_closed))
        elif kind==2:
            group=_read_group(reader) if reader.boolean() else None
            events.append(FileIntegralTail(group,reader.boolean()))
        elif kind==3:events.append(FileIntegralFrontier(reader.integer()))
        else:raise IntegralBlockError('Invalid integral event tag')
    facts=_read_facts(reader)
    if reader.position!=len(packet):raise IntegralBlockError('The integral block has trailing content')
    return IntegralPacket(index,number,tuple(events),eof,facts)


@dataclass(frozen=True)
class PointPacket:
    """一个已完整解码的组点块；字段含义同IntegralPacket，事件为组点或延迟错误。"""
    file_index: int  # 原来源声明中的零起文件序号，不按worker完成先后重排。
    number: int  # 当前文件从0递增的块序号。
    events: tuple  # SameTimeGroupSummary或DeferredPointError，按文件内时间顺序。
    eof: bool  # 原帧读尽且读取器/组点owner已关闭；资源释放另等finished控制确认。
    facts: dict  # 本文件截至本包的累计事实，比面积包多frame_identity。


def point_cost(event):
    """按固定字段估算一个组点事件的保守编码与展开字节数，不遍历值内容。

    参数: event为SameTimeGroupSummary（组点）或DeferredPointError（延迟错误）。
    返回: tuple[int, int]，依次为保守编码字节数及模型展开字节数，不含整包事实。
    异常: 未知事件时IntegralBlockError；延迟错误原文不能编码为UTF-8时UnicodeEncodeError。
    编码上界：时间等整数最多18字节，单个数值最多39字节；展开上界与decode_points的charge一致。
    """
    from .file_group_points import DeferredPointError
    from .file_integral_terms import SameTimeGroupSummary
    if type(event) is SameTimeGroupSummary:
        count=len(event.first_values)
        # 单帧组点只传一份值；多帧组点传首值、末值和每个信号一个冲突位置。
        if event.count==1:return 23+39*count,512+448*count
        return 41+96*count,512+832*count
    if type(event) is DeferredPointError:
        size=len(event.message.encode('utf-8'))
        return 24+size,512+4*size
    raise IntegralBlockError('Unknown group point event')


def point_facts_cost(facts, cache):
    """估算组点包事实的传输和展开字节数；两种包事实相同，直接沿用facts_cost。

    参数: facts为含frame_identity的事实dict；cache为本批兼容字段费用缓存dict，同facts_cost。
    返回: tuple[int, int]，与facts_cost相同。
    异常: 缺字段时KeyError；原时间类型或UTF-8编码错误继续传播。
    """
    return facts_cost(facts,cache)


def _write_facts(writer,facts):
    """写文件事实：面积包在事件之后，组点包在事件之前。参数: writer为编码器；facts为固定事实dict。返回: None。
    异常: 字段集合不符时ValueError；帧型结构非法或超长时IntegralBlockError。
    """
    keys(facts,_POINT_FACTS)
    for name in _FACTS[:4]:writer.integer(facts[name])
    for name in _FACTS[4:6]:writer.decimal(facts[name])
    writer.count(len(facts['compatibility_fields']))
    for name,value in facts['compatibility_fields']:
        encoded=name.encode('utf-8');writer.count(len(encoded));writer.add(encoded);writer.byte(value)
    identity=facts['frame_identity']
    # 帧型为None表示本文件尚无目标帧；否则是（扩展帧, FD）两个bool，供主进程跨文件核对。
    if identity is None:writer.byte(0)
    else:
        if type(identity) is not tuple or len(identity)!=2 or any(type(item) is not bool for item in identity):
            raise IntegralBlockError('The integral frame type needs two bool values')
        writer.byte(1);writer.byte(identity[0]);writer.byte(identity[1])
    # 文件日期参照（None表示没有日期）及其是否写到秒以下。
    if facts['anchor_ns'] is not None and type(facts['anchor_ns']) is not int or type(facts['anchor_fraction']) is not bool:
        raise IntegralBlockError('Invalid integral file date reference')
    writer.integer(facts['anchor_ns']);writer.byte(facts['anchor_fraction'])


def _read_facts(reader):
    """恢复文件事实。参数: reader为已读到事实位置的解码器（面积包在事件之后，组点包在EOF之后）。
    返回: dict，字段同_POINT_FACTS。异常: 计数非法、截断或展开超限时IntegralBlockError；非法UTF-8继续传播。
    """
    facts={name:reader.integer() for name in _FACTS[:4]}
    facts.update({name:reader.decimal() for name in _FACTS[4:6]})
    compatibility=[]
    for _ in range(reader.count()):
        size=reader.count(WIRE_LIMIT);reader.charge(256+4*size)
        compatibility.append((reader.take(size).decode('utf-8'),reader.boolean()))
    facts['compatibility_fields']=tuple(compatibility)
    facts['frame_identity']=(reader.boolean(),reader.boolean()) if reader.boolean() else None
    facts['anchor_ns'],facts['anchor_fraction']=reader.integer(),reader.boolean()
    if facts['anchor_ns'] is not None and not -(1<<63)<=facts['anchor_ns']<(1<<63):
        raise IntegralBlockError('The integral file date reference is out of range')
    if any(type(facts[name]) is not int or facts[name]<0 for name in ('count','decode_calls')):
        raise IntegralBlockError('Invalid integral file count')
    return facts


def _check_point_time(value):
    """核组点时间。参数: value为已解码或待编码的时间。返回: None。异常: 不是int64整数时IntegralBlockError。"""
    if type(value) is not int or not -(1<<63)<=value<(1<<63):raise IntegralBlockError('Group point times must be int64 nanoseconds')


def _check_point_group(group):
    """编码前核组点使用组内位置的约定。

    参数: group为SameTimeGroupSummary。返回: None。
    异常: 时间、帧数、组内位置或冲突位置不合约定时IntegralBlockError。
    约定：first_sequence为0，last_sequence为帧数减1，冲突位置是组内第几帧（1至帧数减1）；
    不传来源原序号，主进程按文件位置另加偏移（A2-2）。
    """
    _check_point_time(group.time_ns)
    count=group.count
    if type(count) is not int or count<1 or group.first_sequence!=0 or group.last_sequence!=count-1:
        raise IntegralBlockError('Invalid group point frame count or position')
    size=len(group.first_values)
    if size>4096 or len(group.last_values)!=size or len(group.first_conflicts)!=size:
        raise IntegralBlockError('Group point signal counts do not match')
    if count==1:
        if group.first_values!=group.last_values or any(value is not None for value in group.first_conflicts):
            raise IntegralBlockError('A single-frame group point cannot have different last values or conflicts')
    elif any(value is not None and (type(value) is not int or not 1<=value<count) for value in group.first_conflicts):
        raise IntegralBlockError('Invalid group point conflict position')


def encode_points(file_index,number,events,eof,facts):
    """编码一个组点块，事实在事件之前，数值位型不变。

    参数: file_index和number为非负文件/块号；events为SameTimeGroupSummary或DeferredPointError的tuple，
        最多MAX_POINTS个；eof为本文件数据终点bool；facts为含frame_identity的累计事实dict。
    返回: bytes，含包头最多512KiB，标志P5G1。
    异常: 事件过多、未知事件、组点约定不符、错误类型不在DEFERRED_KINDS、原文超过256KiB或包超限时
        IntegralBlockError；事实字段不符时ValueError；编码原错误继续传播。
    """
    from .file_group_points import DeferredPointError
    from .file_integral_terms import SameTimeGroupSummary
    if len(events)>MAX_POINTS:raise IntegralBlockError('A group point packet has more than 2048 events')
    writer=_Writer();writer.integer(file_index);writer.integer(number);writer.byte(eof)
    _write_facts(writer,facts)
    writer.count(len(events))
    for event in events:
        if type(event) is SameTimeGroupSummary:
            _check_point_group(event)
            single=event.count==1
            # 0为单帧组点，1为多帧组点；多帧另写帧数、末值和冲突位置。
            writer.byte(0 if single else 1);writer.integer(event.time_ns)
            if not single:writer.integer(event.count)
            writer.count(len(event.first_values))
            for value in event.first_values:_write_scalar(writer,value)
            if not single:
                for value in event.last_values:_write_scalar(writer,value)
                for value in event.first_conflicts:writer.integer(value)
        elif type(event) is DeferredPointError:
            _check_point_time(event.time_ns)
            # 类型按固定序号编码，不传类名；只接受四种内建类型本身，不接受子类。
            kind=next((index for index,item in enumerate(DEFERRED_KINDS) if event.kind is item),None)
            if kind is None:raise IntegralBlockError('Unsupported deferred error type')
            encoded=event.message.encode('utf-8')
            if len(encoded)>POINT_MESSAGE_LIMIT:raise IntegralBlockError('The deferred error text is larger than 256 KiB')
            writer.byte(2);writer.integer(event.time_ns);writer.byte(kind);writer.count(len(encoded));writer.add(encoded)
        else:raise IntegralBlockError('Unknown group point event')
    return _HEAD.pack(b'P5G1',len(writer.body))+writer.body


def decode_points_prefix(packet):
    """收包时只核包头并读到文件事实为止，不解码事件。

    参数: packet为encode_points产生的bytes。
    返回: tuple，依次为文件序号int、块号int、eof bool和facts dict。
    异常: 标志、长度、编号或事实非法时IntegralBlockError；非法UTF-8继续传播。
    事件部分的合法性留到decode_points在归并读回时检查，本函数不代替它。
    """
    reader=_Reader(packet,b'P5G1');index=reader.integer();number=reader.integer();eof=reader.boolean()
    if any(type(value) is not int or value<0 for value in (index,number)):raise IntegralBlockError('Invalid group point file or block number')
    return index,number,eof,_read_facts(reader)


def decode_points(packet):
    """完整恢复一个组点块，并核完整消费与有界模型。

    参数: packet为encode_points产生的bytes。
    返回: PointPacket，事件按原顺序；组点的组内位置按A2-2约定恢复。
    异常: 截断、非法计数/事件/位置、未知错误类型或展开超过4MiB时IntegralBlockError；
        非法UTF-8及数值模型构造错误继续传播。只重建列出的模型，不加载任意类。
    """
    from .file_group_points import DeferredPointError
    from .file_integral_terms import SameTimeGroupSummary
    reader=_Reader(packet,b'P5G1');index=reader.integer();number=reader.integer();eof=reader.boolean()
    if any(type(value) is not int or value<0 for value in (index,number)):raise IntegralBlockError('Invalid group point file or block number')
    facts=_read_facts(reader)
    events=[]
    for _ in range(reader.count(MAX_POINTS)):
        kind=reader.byte()
        if kind in (0,1):
            time=reader.integer();_check_point_time(time)
            frames=1 if kind==0 else reader.integer()
            if kind==1 and (type(frames) is not int or frames<2):raise IntegralBlockError('Invalid frame count of a multi-frame group point')
            size=reader.count()
            # 先按信号数付组结构费用，每个数值另由_read_scalar付384字节。
            reader.charge(512+64*size)
            first=tuple(_read_scalar(reader) for _ in range(size))
            if kind==0:
                last,conflicts=first,(None,)*size
            else:
                last=tuple(_read_scalar(reader) for _ in range(size))
                conflicts=tuple(reader.integer() for _ in range(size))
                if any(value is not None and not 1<=value<frames for value in conflicts):
                    raise IntegralBlockError('Invalid group point conflict position')
            events.append(SameTimeGroupSummary(time,0,frames-1,frames,first,last,conflicts))
        elif kind==2:
            time=reader.integer();_check_point_time(time)
            position=reader.byte();size=reader.count(POINT_MESSAGE_LIMIT)
            if position>=len(DEFERRED_KINDS):raise IntegralBlockError('Invalid deferred error type')
            reader.charge(512+4*size)
            events.append(DeferredPointError(time,DEFERRED_KINDS[position],reader.take(size).decode('utf-8')))
        else:raise IntegralBlockError('Invalid group point event tag')
    if reader.position!=len(packet):raise IntegralBlockError('The group point block has trailing content')
    return PointPacket(index,number,tuple(events),eof,facts)
