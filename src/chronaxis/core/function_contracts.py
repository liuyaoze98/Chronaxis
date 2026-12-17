"""列出已实现内置逐点函数的固定签名与编译、质量、更新和后端契约。

本目录供宿主查询现行版本的能力，不创建数据、运行回调或扩大AST白名单。
编译器及对应数值内核负责实际检查；注册时以内置名称集合消除冲突。
"""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class BuiltinFunctionContract:
    """只读的内置函数契约。字符串描述明确参数、常量、输出、失效与更新政策。"""
    name: str
    version: str
    signature: str
    inputs: str
    constants: str
    output: str
    validity: str
    updates: str = 'real updates of the normal expression inputs'
    history_ns: int = 0
    pure: bool = True
    backends: tuple = ('reference','numpy')


def _catalog(version):
    """构造一个版本的真实内置目录。参数: 4。返回: 只读名称映射。异常: 内部描述冲突。"""
    spec_version = 'functions-v4-b6'
    items = {}
    def add(name,args,inputs,constants,output,validity,updates='real updates of the normal expression inputs'):
        """登记单一语义描述。参数: 固定签名及规则文本。返回: None。异常: 重复名称。"""
        if name in items:
            raise ValueError('Duplicate built-in function description')
        items[name] = BuiltinFunctionContract(name,spec_version,f'{name}({args})',inputs,constants,output,validity,updates)
    add('abs','x','number','keeps the operand scale','absolute value of the same type, with the input unit','input reasons; the int64 minimum overflows')
    add('isclose','a,b,*,atol,rtol','comparable numbers','non-negative finite literal tolerances; rtol has no unit',
        'BOOL, unit 1','invalid input or float intermediate; the relative error is asymmetric')
    add('quantity','value,unit','finite number literal','the unit must be a registered string literal',
        'the given scale and the matching numeric dtype','invalid constants are refused before running','no real sample updates')
    add('to_unit','x,unit','number of a compatible quantity','explicit unit literal','target scale; float64 when needed',
        'incompatible units are refused before running; precision and range are checked per sample')
    add('where','condition,when_true,when_false','BOOL condition and compatible numbers','bare numbers take the one declared scale',
        'common numeric type and unit of the branches','an unknown condition picks no branch; only reasons of the active path are merged','real updates of the active branch, a switch, or recovery from unknown')
    for name in ('minimum','maximum'):
        add(name,'a,b,*rest','at least two compatible numbers','ambiguous bare constants need quantity','common type and standard scale',
            'any needed input that is unknown makes the result unknown; missing channels are not ignored')
    add('clip','x,lower,upper','three compatible numbers','the limits are checked in order before running; ambiguous values need quantity','common type and standard scale',
        'reversed limits at run time give DOMAIN_ERROR; missing needed inputs make the result unknown')
    add('square','x','number with a unit that can be squared','keeps the fixed width and the unit conversion that applies','squared value and unit','fixed-width or float overflow is invalid')
    add('sqrt','x','known quantity that has a square root','the scale is normalized first','float64, square-root quantity','negative numbers or precision failures are invalid')
    add('mod','a,b','integers of one type with unit 1','bare integers fit the fixed width','the integer dtype, unit 1',
        'a zero divisor is invalid; the remainder takes the sign of the divisor')
    for name,args,output in (('bit_test','x,bit','BOOL'),('bit_extract','x,start,width','uint64')):
        add(name,args,'64-bit two\'s complement of an integer with unit 1','bit positions and widths must be within 0 to 63',
            output+', unit 1','invalid input makes the result invalid')
    for name in ('to_int64','to_uint64','to_float64'):
        add(name,'x','number','an explicitly chosen scale first, otherwise the standard scale',name[3:]+', chosen unit',
            'precision loss or going beyond the target width is invalid')
    add('enum_code','x','enum source with code_dtype','label strings are not accepted','the integer code, unit 1',
        'raw code quality on its own; label positions are not used as codes')
    add('lookup','x,table,*,mode="linear",bounds="invalid"','number in a unit compatible with the table axis',
        'a declared table name, with mode and bounds as string literals','table output unit; float64 for linear, the declared type for steps',
        'precision and range checks; only an explicit clamp holds out-of-range positions at the limits')
    return MappingProxyType(items)


_CURRENT = _catalog(4)


def builtin_function_specs(config_version=4):
    """查询指定语法版本的内置函数。参数: 配置版本4。返回: 只读契约映射。异常: 未支持版本。"""
    if type(config_version) is not int or config_version != 4:
        raise ValueError('The built-in function list needs config 4')
    return _CURRENT
