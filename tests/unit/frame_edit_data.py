"""CAN-TOOLS-03（解码导出、按信号改写）测试共用的合成数据：一份DBC与一份ASC。

2026-12-19 | [school] liuyaoze。
来源: 与主会话的验收数据C:/Chronaxis-Work/ct3-accept/accept.dbc、a.asc内容相同（方案Docs/Plans/CAN-TOOLS-03.md第十三节第2小节有逐帧说明），
    测试自带一份，不依赖那个目录。
DBC的四个报文:
    BMS_Status（0x1E5，8字节）：PackVoltage第0、1字节Intel无符号16位、系数0.1、范围0至6553.5 V；PackCurrent第2、3字节Intel有符号16位、
        系数0.1 A；Mode第4字节低4位，取值表0=Idle、1=Charging、2=Discharging、15=Invalid；Temp第5字节、偏移-40、范围-40至215 degC；
        BMS_Counter第6字节低4位；BMS_Checksum第7字节。
    VCU1（0x2AE）：VehSpd为Motorola起始位7、16位（第0、1字节高字节在前）、系数0.01；Torque为Motorola有符号12位、起始位19
        （第2字节低4位是高位、第3字节是低8位）、系数0.5；VCU_Counter、VCU_Checksum同BMS_Status。
    MuxMsg（0x3E8）：Page是多路选择（第0字节）；ValueA只在Page=0的帧里（第1、2字节Intel 16位）；ValueB只在Page=1的帧里（第1字节、系数2）。
    FloatMsg（0x3E9）：F32为第0至3字节Intel单精度浮点（DBC写[0|0]，即没有范围）。
ASC: 日期行2026-07-03 15:59:06，22帧；含DBC里没有的0x700、通道2的0x1E5、位段用的0x7E8、3.5秒的4字节短帧。
"""

from pathlib import Path

DBC_TEXT = '''VERSION ""

NS_ :

BS_:

BU_: ECU

BO_ 485 BMS_Status: 8 ECU
 SG_ PackVoltage : 0|16@1+ (0.1,0) [0|6553.5] "V" Vector__XXX
 SG_ PackCurrent : 16|16@1- (0.1,0) [-3276.8|3276.7] "A" Vector__XXX
 SG_ Mode : 32|4@1+ (1,0) [0|15] "" Vector__XXX
 SG_ Temp : 40|8@1+ (1,-40) [-40|215] "degC" Vector__XXX
 SG_ BMS_Counter : 48|4@1+ (1,0) [0|15] "" Vector__XXX
 SG_ BMS_Checksum : 56|8@1+ (1,0) [0|255] "" Vector__XXX

BO_ 686 VCU1: 8 ECU
 SG_ VehSpd : 7|16@0+ (0.01,0) [0|655.35] "km/h" Vector__XXX
 SG_ Torque : 19|12@0- (0.5,0) [-1024|1023.5] "Nm" Vector__XXX
 SG_ VCU_Counter : 48|4@1+ (1,0) [0|15] "" Vector__XXX
 SG_ VCU_Checksum : 56|8@1+ (1,0) [0|255] "" Vector__XXX

BO_ 1000 MuxMsg: 8 ECU
 SG_ Page M : 0|8@1+ (1,0) [0|255] "" Vector__XXX
 SG_ ValueA m0 : 8|16@1+ (1,0) [0|65535] "" Vector__XXX
 SG_ ValueB m1 : 8|8@1+ (2,0) [0|510] "" Vector__XXX

BO_ 1001 FloatMsg: 8 ECU
 SG_ F32 : 0|32@1- (1,0) [0|0] "" Vector__XXX

VAL_ 485 Mode 0 "Idle" 1 "Charging" 2 "Discharging" 15 "Invalid" ;
SIG_VALTYPE_ 1001 F32 : 1;
'''

# 只有BMS_Status的另一份DBC：测试“几个通道配了DBC而不是每份都有这个报文”。
BMS_ONLY_DBC_TEXT = DBC_TEXT.split('\nBO_ 686 VCU1')[0] + '\n\nVAL_ 485 Mode 0 "Idle" 1 "Charging" 2 "Discharging" 15 "Invalid" ;\n'

ASC_TEXT = '''date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
internal events logged
Begin TriggerBlock Fri Jul 03 03:59:06.000 pm 2026
   0.000000 1  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.100000 1  3E8             Rx   d 8 00 34 12 00 00 00 00 00
   0.200000 1  3E9             Rx   d 8 00 00 C0 3F 00 00 00 00
   0.250000 1  2AE             Rx   d 8 0D C5 9F 38 00 00 00 56
   0.300000 1  700             Rx   d 8 01 02 03 04 05 06 07 08
   0.400000 2  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.600000 1  7E8             Rx   d 8 00 00 00 00 04 E7 00 00
   0.750000 1  2AE             Rx   d 8 0D CA 9F 38 00 00 01 50
   1.000000 1  1E5             Rx   d 8 AD 0F 83 FF A1 41 51 8E
   1.100000 1  3E8             Rx   d 8 01 64 00 00 00 00 00 00
   1.250000 1  2AE             Rx   d 8 0D CF 9F 38 00 00 02 4A
   1.750000 1  2AE             Rx   d 8 0D D4 9F 38 00 00 03 44
   2.000000 1  1E5             Rx   d 8 AE 0F 83 FF A2 41 52 8B
   2.100000 1  3E8             Rx   d 8 00 35 12 00 00 00 00 00
   2.200000 1  3E9             Rx   d 8 00 00 80 BE 00 00 00 00
   2.250000 1  2AE             Rx   d 8 0D D9 9F 38 00 00 04 3E
   2.600000 1  7E8             Rx   d 8 00 00 00 00 03 20 00 00
   2.750000 1  2AE             Rx   d 8 0D DE 9F 38 00 00 05 38
   3.000000 1  1E5             Rx   d 8 AF 0F 83 FF A7 41 53 84
   3.100000 1  3E8             Rx   d 8 02 00 00 00 00 00 00 00
   3.250000 1  2AE             Rx   d 8 0D E3 9F 38 00 00 06 32
   3.500000 1  1E5             Rx   d 4 AC 0F 83 FF
End TriggerBlock
'''


def write_files(root: Path) -> tuple:
    """把DBC与ASC写进一个目录。

    参数: root (Path): 已存在的目录。
    返回: (accept.dbc路径, bms_only.dbc路径, a.asc路径)。
    异常: OSError为写不了文件。
    """
    dbc, other, asc = root / 'accept.dbc', root / 'bms_only.dbc', root / 'a.asc'
    dbc.write_text(DBC_TEXT, encoding='ascii')
    other.write_text(BMS_ONLY_DBC_TEXT, encoding='ascii')
    asc.write_text(ASC_TEXT, encoding='ascii')
    return dbc, other, asc
