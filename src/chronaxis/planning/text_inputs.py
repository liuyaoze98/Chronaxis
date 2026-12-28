"""静态解释新的ASC、BLF、MF4、原始CAN表与测量信号文件的配置，不打开输入或DBC。

来源使用既有name/time/dbc_by_channel及path或有序paths；parser明确ASC版本
或CSV布局/时间模式。offsets可逐文件声明相对于共同time.offset的额外平移，
不自动猜跨日、设备同步或日期。返回CANTextSpec及规范来源身份供公共AnalysisRunner。
"""

from hashlib import sha256
from pathlib import Path

from ..core.models import TimebaseSpec
from ..core.types import TimeType
from ..sources.asc import ASCSpec
from ..sources.blf import BLFSpec
from ..sources.frame_kinds import LOG_SUFFIXES, path_kind
from ..sources.mdf_spec import MDFSignalSpec, MDFSpec
from ..sources.raw_csv import CANCSVSpec,CSVTimeSpec
from ..sources.raw_csv_layout import CANCSVLayout
from ..sources.text_can_spec import CANTextSpec
from ..timebase.conversion import checked_add_ns
from .checks import (PlanValidationError,absolute_path,array_at,canonical,choice_at,coordinate_at,file_merge_at,
    duration_at,fixed_zone_minutes,metadata_at,model_at,object_at,text_at,timezone_at)
from .models import SourcePlan


def _declared_files(raw: dict, base: 'Path', path: str) -> tuple:
    """各种文件来源共有的部分：来源名、时间设置、文件与逐文件的偏移、开始时刻。

    参数: raw (dict): 已核对键的来源配置；base (Path): 配置文件目录；path (str): 报错位置。
    返回: (来源名, time原文, 时间种类, 单位, TimebaseSpec, 时区分钟数或None, 路径, 逐文件偏移, 加上来源偏移后的逐文件平移, 逐文件开始时刻)。
    异常: PlanValidationError；不读文件。
    """
    name=text_at(raw['name'],path+'.name',identifier=True)
    clock=object_at(raw['time'],path+'.time',('time_type','unit'),('origin','offset','timezone'))
    time_type=choice_at(clock['time_type'],('relative','absolute'),path+'.time.time_type')
    unit=choice_at(clock['unit'],('s','ms','us','ns','ISO8601'),path+'.time.unit')
    if time_type=='relative':
        if 'origin' not in clock or 'timezone' in clock or unit=='ISO8601':
            raise PlanValidationError(path+'.time','relative needs a common origin and no calendar time zone')
        origin=text_at(clock['origin'],path+'.time.origin')
        clock_id='relative_'+sha256(origin.encode('utf-8')).hexdigest()[:16]
    else:
        if 'origin' in clock:
            raise PlanValidationError(path+'.time.origin','absolute does not accept a relative origin')
        origin=None; clock_id='utc'
    timebase=model_at(TimebaseSpec,path+'.time',clock_id,TimeType(time_type),origin)
    offset=coordinate_at(clock.get('offset','0s'),path+'.time.offset')
    zone=fixed_zone_minutes(clock['timezone'],path+'.time.timezone') if 'timezone' in clock else None
    if ('path' in raw)==('paths' in raw):
        raise PlanValidationError(path,'write exactly one of path and paths')
    names=[raw['path']] if 'path' in raw else array_at(raw['paths'],path+'.paths')
    if not 1<=len(names)<=4096:
        raise PlanValidationError(path+'.paths','needs 1 to 4096 files in order')
    paths=tuple(absolute_path(item,base,f'{path}.paths[{i}]') for i,item in enumerate(names))
    offsets=array_at(raw.get('offsets',['0s']*len(paths)),path+'.offsets')
    if len(offsets)!=len(paths):
        raise PlanValidationError(path+'.offsets','the number of per-file offsets must equal the number of paths')
    # 逐文件偏移单独保留：没有日期的文件导出时用它接续；分析平移为来源偏移与逐文件偏移之和。
    file_shifts=tuple(coordinate_at(value,f'{path}.offsets[{i}]') for i,value in enumerate(offsets))
    shifted=tuple(model_at(checked_add_ns,f'{path}.offsets[{i}]',offset,value) for i,value in enumerate(file_shifts))
    starts=raw.get('starts',[None]*len(paths))
    if len(starts)!=len(paths):
        raise PlanValidationError(path+'.paths','the number of per-file starts must equal the number of files')
    return name,clock,time_type,unit,timebase,zone,paths,file_shifts,shifted,starts


def parse_mdf_source(raw: dict, base: 'Path', path: str) -> 'SourcePlan':
    """测量信号来源（signal_mdf）。参数: raw (dict): 来源配置；base (Path): 配置文件目录；path (str): 报错位置。返回: SourcePlan。异常: PlanValidationError；不读文件。"""
    raw=object_at(raw,path,('name','source_type','time'),('path','paths','offsets','starts','metadata'))
    name,clock,time_type,unit,timebase,zone,paths,file_shifts,shifted,starts=_declared_files(raw,base,path)
    if unit!='s':
        raise PlanValidationError(path+'.time.unit','MDF times are in seconds; leave out unit')
    inputs=tuple(model_at(MDFSpec,path,file,shift,time_type=='absolute',zone,file_shift,start) for file,shift,file_shift,start in zip(paths,shifted,file_shifts,starts))
    spec=model_at(MDFSignalSpec,path,name,inputs,timebase)
    identity=dict(raw,paths=tuple(str(item) for item in paths)); identity.pop('path',None)
    return SourcePlan(name,'signal_mdf',spec,unit,clock.get('timezone'),canonical(identity),metadata_at(raw.get('metadata',{}),path+'.metadata'))


def parse_text_source(raw,base,path,*,bit_channel: 'int | None' = None):
    """建立一个明确的新文本CAN来源。参数: raw原对象、base配置目录、path错误位置；
        bit_channel (int | None): 来源没有dbc_by_channel时，由它的位段信号（BIT-SIGNAL-01）给出的0基解码通道；没有时为None。
    返回: SourcePlan。异常: PlanValidationError定位配置问题；不发生原始输入I/O。
    """
    # dbc_by_channel可以省略（FRAME-CONVERT-01）：只导出、转换原帧时用不到DBC；要解码信号的配置项在用到时报错（inputs.require_dbc）。
    raw=object_at(raw,path,('name','source_type','time'),('path','paths','parser','offsets','starts','metadata','input_check','file_merge','dbc_by_channel') + (('reader_options',)))
    source_type=choice_at(raw['source_type'],('can_asc','asc_or_blf','can_mdf','raw_can_csv'),path+'.source_type')
    name,clock,time_type,unit,timebase,zone,paths,file_shifts,shifted,starts=_declared_files(raw,base,path)
    if source_type=='asc_or_blf' and any(p.suffix.lower() not in LOG_SUFFIXES for p in paths):
        raise PlanValidationError(path+'.paths','automatic reading only supports .asc, .blf, .mf4 and .mdf files')
    channel=channel_number=dbc_path=None
    if 'dbc_by_channel' in raw:
        dbc=raw['dbc_by_channel']
        if type(dbc) is not dict or len(dbc)!=1:
            raise PlanValidationError(path+'.dbc_by_channel','this text CAN source needs one channel-to-DBC entry')
        channel=next(iter(dbc))
        from .channels import channel_index
        channel_number=channel_index(channel,path+'.dbc_by_channel',key=True)
        dbc_path=absolute_path(dbc[channel],base,path+'.dbc_by_channel.'+channel)
    elif bit_channel is not None:
        # 没有DBC但有位段信号：解码通道取位段信号写的通道（BIT-SIGNAL-01）。
        channel_number=bit_channel
    parser=raw.get('parser',{})
    if source_type!='raw_can_csv':
        # parser里都是ASC的选项；全是MF4时没有可写的。
        parser=object_at(parser,path+'.parser',(),() if source_type=='can_mdf' else ('version','encoding','trigger_block_time'))
        if unit!='s':
            raise PlanValidationError(path+'.time.unit','MF4 times are in seconds' if source_type=='can_mdf' else 'ASC text times are in seconds')
        # can_asc、can_mdf不看扩展名，一律按写明的格式读；asc_or_blf按扩展名逐个文件区分。
        kinds=tuple({'can_asc':'asc','can_mdf':'mdf'}.get(source_type) or path_kind(p) for p in paths)
        # BLF文件头与ASC日期行一样是不带时区的当地时间；absolute时两者都必须知道时区。MF4的文件头一般就是UTC，需不需要时区打开文件才知道。
        if time_type=='absolute' and 'blf' in kinds and zone is None:
            from .inputs import BLF_ZONE_REQUIRED
            raise PlanValidationError(path+'.time.timezone',BLF_ZONE_REQUIRED,'missing_field')
        block=choice_at(parser.get('trigger_block_time','auto'),('auto','measurement','block'),path+'.parser.trigger_block_time')
        inputs=tuple(model_at(BLFSpec,path+'.parser',p,shift,zone if time_type=='absolute' else None,file_shift,start) if kind=='blf' else
            model_at(MDFSpec,path+'.parser',p,shift,time_type=='absolute',zone,file_shift,start) if kind=='mdf' else
            model_at(ASCSpec,path+'.parser',p,parser.get('version','auto'),
            parser.get('encoding','utf-8-sig'),'epoch' if time_type=='absolute' else 'relative',zone,shift,file_shift,start,block)
            for p,shift,file_shift,start,kind in zip(paths,shifted,file_shifts,starts,kinds))
    else:
        parser=object_at(parser,path+'.parser',('layout','time_format'),
            ('id_base','length_base','channel_origin','payload_style','rollover_min_drop'))
        layout_raw=parser['layout']
        if type(layout_raw) is dict and type(layout_raw.get('fields')) is dict:
            fields=dict(layout_raw['fields'])
            # 通道列缺省时继承当前来源唯一通道；先还原输入起点，reader只减一次。
            origin=parser.get('channel_origin',0)
            if type(origin) is not int or origin not in (0,1):
                raise PlanValidationError(path+'.parser.channel_origin','the channel origin must be 0 or 1')
            # 没有DBC时没有可继承的通道：表里必须有通道列（或写fixed），否则不知道每帧属于哪一路。
            if 'channel' not in fields and channel_number is None:
                raise PlanValidationError(path+'.parser.layout.fields.channel',
                    'without dbc_by_channel, map the channel column, for example channel: {column: Channel}, or write channel: {fixed: 1}','missing_field')
            if channel_number is not None:
                fields.setdefault('channel',{'fixed':channel_number+origin})
            layout_raw=dict(layout_raw,fields=fields)
        layout=model_at(CANCSVLayout.from_dict,path+'.parser.layout',layout_raw)
        time_format=choice_at(parser['time_format'],('numeric','clock','clock-ms-us-v1','iso8601'),path+'.parser.time_format')
        if ((time_format in ('clock','clock-ms-us-v1') and (time_type!='relative' or unit!='s'))
                or time_format=='iso8601' and (time_type!='absolute' or unit!='ISO8601')
                or time_format=='numeric' and (unit=='ISO8601' or zone is not None)):
            raise PlanValidationError(path+'.time','the time kind, unit or time zone does not match the table parser mode')
        rollover=duration_at(parser['rollover_min_drop'],path+'.parser.rollover_min_drop',positive=True) if 'rollover_min_drop' in parser else None
        inputs=tuple(model_at(CANCSVSpec,path+'.parser',p,layout,
            model_at(CSVTimeSpec,path+'.parser',time_format,unit if time_format=='numeric' else 's',shift,zone,rollover),
            parser.get('id_base','auto'),parser.get('length_base',10),parser.get('channel_origin',0),parser.get('payload_style','spaced'))
            for p,shift in zip(paths,shifted))
    options=object_at(raw.get('reader_options',{}),path+'.reader_options',(),('decode_policy',))
    policy=choice_at(options.get('decode_policy','strict'),
        ('strict','partial','legacy'),path+'.reader_options.decode_policy')
    input_check=choice_at(raw.get('input_check','auto'),('auto','full'),path+'.input_check')
    # ASC/BLF没写时为unset，运行开始时按merge_by_time处理（VOLUME-JOIN-01）；原始CSV不适用，保持按文件顺序。
    if source_type=='raw_can_csv' and 'file_merge' in raw:
        raise PlanValidationError(path+'.file_merge','file_merge only applies to ASC, BLF and MF4 sources')
    merge='concatenate' if source_type=='raw_can_csv' else file_merge_at(raw,path)
    spec=model_at(CANTextSpec,path,name,inputs,dbc_path,channel_number,timebase,policy,input_check,merge)
    identity=dict(raw,paths=tuple(str(p) for p in paths))
    if dbc_path is not None:
        identity['dbc_by_channel']={channel:str(dbc_path)}
    identity.pop('path',None)
    return SourcePlan(name,source_type,spec,unit,clock.get('timezone'),canonical(identity),metadata_at(raw.get('metadata',{}),path+'.metadata'))
