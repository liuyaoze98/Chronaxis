"""config init默认注释模板（annotated.yaml）的英文字段注释（EN-OUTPUT-01/D1）。

2026-12-16 | [school] liuyaoze。程序写出的文件用英文（用户2026-12-15要求）；手册里的YAML示例仍用中文注释。
annotate_manual_examples.py先按manual_example_comments的中文职责词典给模板生成注释，再用本表把每条中文注释
换成英文；表里没有的中文注释报为问题，不留中文、不猜译文。键是中文注释原文，值是英文注释。
"""
import re

# 中文注释原文到英文注释；随中文词典里模板用到的条目增减。
ENGLISH = {
    "限制分析工作进程数；正整数，1表示一个工作进程依次执行":
        "Number of analysis worker processes; a positive integer, 1 means one worker process runs the jobs one after another",
    "声明分析配置结构版本；当前必须填写整数4":
        "Structure version of the analysis config; write the integer 4",
    "设置计算实现、资源上限和数据不全时的处理方式":
        "Calculation backend, resource limits and what to do when data are incomplete",
    "设置会话工作进程上限；普通分析并行读取解码，fast还求同帧贡献；默认1，不含主进程":
        "Worker process limit for the session; a normal analysis reads and decodes in parallel, fast also sums same-frame contributions; default 1, not counting the main process",
    "声明分析值的单位；按物理含义填写，无量纲用字符串\"1\"；按已登记的兼容单位换算数值":
        "Unit of the values, by their physical meaning; write the string \"1\" for no unit. Values are converted between registered compatible units",
    "选择结果单位；从该运算和输入单位支持的输出单位中选择":
        "Result unit; choose one the operation and input units support",
    "0x为十六进制；无前缀为十进制":
        "0x means hex; no prefix means decimal",
    "DBC里的原信号名":
        "Signal name in the DBC",
    "为alarm角色选择上方已定义的分析信号名；仍须符合该角色要求":
        "Signal for the alarm role, chosen from the signals defined above; it must meet the role's requirements",
    "为current角色选择上方已定义的分析信号名；仍须符合该角色要求":
        "Signal for the current role, chosen from the signals defined above; it must meet the role's requirements",
    "为mode角色选择上方已定义的分析信号名；仍须符合该角色要求":
        "Signal for the mode role, chosen from the signals defined above; it must meet the role's requirements",
    "为request角色选择上方已定义的分析信号名；仍须符合该角色要求":
        "Signal for the request role, chosen from the signals defined above; it must meet the role's requirements",
    "为response角色选择上方已定义的分析信号名；仍须符合该角色要求":
        "Signal for the response role, chosen from the signals defined above; it must meet the role's requirements",
    "为signal角色选择上方已定义的分析信号名；仍须符合该角色要求":
        "Signal for the signal role, chosen from the signals defined above; it must meet the role's requirements",
    "为voltage角色选择上方已定义的分析信号名；仍须符合该角色要求":
        "Signal for the voltage role, chosen from the signals defined above; it must meet the role's requirements",
    "为此分析对象取名称，供表达式、规则或结果引用":
        "Name of this item, used by expressions, rules or results",
    "为每一条报文固定填写CAN FD标志；仅当该文件这一属性确实恒定时使用":
        "Fixed CAN FD flag for every frame; use only when it really is the same for the whole file",
    "为每一条报文固定填写扩展ID标志；仅当该文件这一属性确实恒定时使用":
        "Fixed extended-ID flag for every frame; use only when it really is the same for the whole file",
    "为每个CAN通道指定解码用DBC文件；键是通道编号的字符串":
        "DBC file used to decode each CAN channel; the key is the channel number as a string",
    "为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件":
        "Unique rule name; a window's rule and a calculation's scope use it to pick its events",
    "为这个通道指定DBC文件；路径相对当前配置文件，通道键须为字符串":
        "DBC file for this channel; the path is relative to this config file, and the channel key must be a string",
    "为这项计算结果取唯一名称；结果表用它区分计算项":
        "Unique name of this calculation; the result tables use it to tell calculations apart",
    "以摄氏度报告报警期间的平均温度，与上面的温度阈值一致":
        "Reports the average temperature during the alarm in degrees Celsius, the same unit as the thresholds above",
    "使用分析信号名或白名单表达式":
        "A signal name or an allowed expression",
    "列出互相独立的分析任务，每项引用一份分析配置":
        "Independent analysis jobs; each item points to one analysis config",
    "列出可线性插值的分析信号名；仅选择物理上允许中间值的连续量":
        "Signals that can be linearly interpolated; choose only continuous values where in-between values make physical sense",
    "列出希望获得的统计或积分结果，每项独立选择范围和算法":
        "Statistics or integrals you want; each item chooses its own scope and method",
    "列出识别活动或瞬间变化的规则；每项产生有独立ID的事件":
        "Rules that find activities or instant changes; each one produces events with their own IDs",
    "列出输入来源；每项规定数据位置、格式和时间解释方式":
        "Input sources; each gives the data location, format and how times are read",
    "只保留本次任务名称；省略domain表示读取完整输入":
        "Only the job name here; leaving out domain reads the whole input",
    "只声明本次分析使用的信号":
        "Only the signals this analysis uses",
    "命名本次分析数据集；名称写入结果身份字段":
        "Name of this analysis dataset; it goes into the result identity fields",
    "填写CSV时间列的实际表头，大小写和文件一致":
        "Header of the CSV time column, with the same case as in the file",
    "填写DBC中的信号名称，大小写须一致":
        "Signal name in the DBC, with the same upper and lower case",
    "填写由已定义信号组成的真假条件；按要检测的业务情况设置":
        "True/false condition made of signals defined above; set it for the situation you want to detect",
    "填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分":
        "Output frame file name without extension; when several files are written, tell them apart with placeholders such as {source}",
    "声明分析值的单位；按物理含义填写，无量纲用字符串\"1\"；仅标签不执行换算":
        "Unit of the values, by their physical meaning; write the string \"1\" for no unit. A label only; nothing is converted",
    "声明分析文件采用的字段结构版本；新分析填写整数4":
        "Field structure version of the analysis file; write the integer 4 for a new analysis",
    "声明实际测点；pack_terminal表示电池包端，须依据接线和设备定义":
        "Where the value is measured; pack_terminal means the battery pack terminals. Base it on the wiring and device definitions",
    "声明正负值的业务含义；positive_is_charge表示正电流为充电，不执行取反":
        "What positive and negative values mean; positive_is_charge means positive current is charging, and no sign is flipped",
    "声明独立批量任务文件的结构版本；当前填写整数1":
        "Structure version of the batch file; write the integer 1",
    "声明输入时间数值的单位；根据文件说明填写s/ms/us/ns等受支持单位":
        "Unit of the input times; write a supported unit such as s, ms, us or ns, as the file uses",
    "外层最多同时执行4个独立任务；实际并行数不超过任务数":
        "Run up to 4 independent jobs at once; never more than the number of jobs",
    "批量外层负责并行；子任务保持1，避免嵌套进程池":
        "The batch runs jobs in parallel; keep 1 here to avoid nested process pools",
    "把日志通道对应到实际DBC；不能靠名称猜测":
        "Maps log channels to their DBC files; nothing is guessed from names",
    "把输入字段定义为有名称、类型、单位和有效期的分析信号":
        "Turns input fields into signals with a name, type, unit and expire time",
    "把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范":
        "Turns input state codes into analysis values; each item is [input code, result value], with codes from the device specification",
    "指定CAN FD标志如何从CSV取得；选择column读列或fixed固定值":
        "Where the CAN FD flag comes from in the CSV: column reads a column, fixed gives a fixed value",
    "指定信号导出网格间隔；依据输出采样需求填写":
        "Grid spacing for the signal export; set it for the output sampling you need",
    "指定单个输入文件；相对路径从本配置文件所在目录计算":
        "One input file; a relative path starts from this config file's folder",
    "指定原始CSV时间文本格式；按文件的时间列格式填写":
        "Text format of the raw CSV times; match the time column in the file",
    "指定参与计算的数值或信号表达式；引用前面已定义的信号":
        "Value or signal expression to calculate; uses signals defined above",
    "指定实际数据长度如何从CSV取得；选择column读列或fixed固定值":
        "Where the data length comes from in the CSV: column reads a column, fixed gives a fixed value",
    "指定扩展ID标志如何从CSV取得；选择column读列或fixed固定值":
        "Where the extended-ID flag comes from in the CSV: column reads a column, fixed gives a fixed value",
    "指定报文ID如何从CSV取得；选择column读列或fixed固定值":
        "Where the frame ID comes from in the CSV: column reads a column, fixed gives a fixed value",
    "指定报文ID文本按几进制解释；从导出格式取得":
        "Number base of the frame ID text; take it from the export format",
    "指定报文时间如何从CSV取得；选择column读列或fixed固定值":
        "Where the frame time comes from in the CSV: column reads a column, fixed gives a fixed value",
    "指定数据字节如何从CSV取得；选择column读列或fixed固定值":
        "Where the data bytes come from in the CSV: column reads a column, fixed gives a fixed value",
    "指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名":
        "Raw field in the source: the column header for CSV; channel, frame ID and DBC signal name for CAN",
    "指定表示充电的状态；写整数状态码或取值表文字（须完全相同），多个时写列表":
        "States that mean charging: integer state codes or value table text (must match exactly); write a list for several",
    "指定该任务的分析配置文件；相对于批量配置文件所在目录":
        "Analysis config of this job; relative to the batch file's folder",
    "按报文ID和DBC信号名定位":
        "Located by frame ID and DBC signal name",
    "按指定规则的每次事件分别计算；填写前面rules中的name":
        "Calculate once per event of this rule; write a name from rules above",
    "提供本预设的业务参数；各预设支持的字段不同，不能互相套用":
        "Business settings for this preset; each preset has its own fields",
    "明确指定哪条已有信号担任每个角色；角色名由预设定义":
        "Which defined signal plays each role; the preset defines the role names",
    "最多4个文件工作进程；实际并行数不超过输入文件数":
        "Up to 4 worker processes for files; never more than the number of input files",
    "本例为CSV、内存或多来源会话，当前仅支持单进程":
        "This example is a CSV, in-memory or multi-source session, which supports one process only",
    "相对本配置所在目录的输入路径":
        "Input path, relative to this config file's folder",
    "给分析信号取名称；后续表达式和计算通过此名称引用它":
        "Signal name; expressions and calculations below use this name",
    "给本次预设实例取唯一名称；展开的规则/计算名称使用此前缀":
        "Unique name of this preset; the rules and calculations it creates start with this name",
    "设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写":
        "How long one valid update is held; set it from the sample period and how old the data may be",
    "设置充电判断的电流下限；按业务目标填写，单位A":
        "Lowest current that counts as charging; set it for your goal, in A",
    "设置充电条件连续成立多久才确认；按业务要求填写":
        "How long the charging condition must hold before it is confirmed; set it for your needs",
    "设置当前来源的文本解析、列映射或解码行为；可用子字段取决于来源格式":
        "Text parsing, column mapping or decoding for this source; the fields allowed depend on the source format",
    "设置恢复的低阈值；按业务允许恢复范围填写":
        "Low threshold to exit the alarm; set it for the range that counts as recovered",
    "设置故障点之前保留的时长；按需要观察的故障前过程填写":
        "How long to keep before the fault; set it for how much lead-up you want to see",
    "设置故障点之后保留的时长；与pre至少一项大于0":
        "How long to keep after the fault; pre or post must be above 0",
    "设置本次分析名称及可选的对象、会话和时间范围":
        "Analysis name, plus optional entity, session and time range",
    "设置本次分析的并行处理方式":
        "How this analysis runs in parallel",
    "设置独立信号输出网格；不修改分析时的信号历史和积分":
        "Separate output grid for signals; it does not change the signal history or integrals of the analysis",
    "设置请求到响应的最大允许延迟；必须不小于最小延迟":
        "Longest allowed delay from request to response; must not be less than the shortest delay",
    "设置进入报警的高阈值；必须大于恢复阈值":
        "High threshold to enter the alarm; must be above the exit threshold",
    "设置进入条件需连续成立的等待时间；0s表示不额外等待":
        "How long the enter condition must hold before entering; 0s means no extra wait",
    "设置进入活动的条件；与退出条件分别判断":
        "Condition to enter the activity; checked separately from the exit condition",
    "设置退出条件需连续成立的等待时间；0s表示不额外等待":
        "How long the exit condition must hold before exiting; 0s means no extra wait",
    "设置退出活动的条件；按恢复要求填写":
        "Condition to exit the activity; set it for what counts as recovered",
    "说明原始CAN CSV如何组成每条报文":
        "How each frame is built from the raw CAN CSV",
    "说明输入时间数值的类型、单位、共同起点和校准偏移":
        "Type, unit, common start and correction offset of the input times",
    "输入含DBC未定义ID且没有帧型列，需明确本文件均为标准ID、经典CAN。":
        "The input has IDs the DBC does not define and no frame type columns, so state that every frame in this file is a standard-ID classic CAN frame.",
    "输入报文路径与对应DBC；格式按扩展名识别":
        "Input frame files and their DBC; the format comes from the extension",
    "选择业务任务；charge_session充电、fault_context报警上下文、command_response配对、threshold_excursion阈值":
        "Task type: charge_session charging, fault_context alarm context, command_response request/response pairs, threshold_excursion threshold",
    "选择分析值类型；float64小数、int64有符号整数、uint64非负整数、bool真假、enum状态名称":
        "Value type: float64 decimal, int64 signed integer, uint64 non-negative integer, bool true/false, enum state name",
    "选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本":
        "Frame ID that carries the signal, from the DBC; an integer or a hex/decimal string",
    "选择数据格式；memory内存记录、signal_csv物理量表、signal_mdf测量文件里的信号、can_blf/can_asc/can_mdf/raw_can_csv原始CAN":
        "Data format: memory for in-memory records, signal_csv for a table of values, signal_mdf for signals of a measurement file, can_blf/can_asc/can_mdf/raw_can_csv for raw CAN",
    "选择活动或变化识别算法；本例分别用进入和退出条件判断活动，避免一个阈值附近反复切换":
        "How activities or changes are found; here separate enter and exit conditions stop it from switching back and forth around one threshold",
    "选择活动或变化识别算法；本例进入和退出条件各需保持指定时长才确认状态变化":
        "How activities or changes are found; here the enter and exit conditions must each hold for a set time before a change is confirmed",
    "选择统计或积分方法":
        "Statistic or integral method",
    "选择要导出的分析信号名；来自前面的信号定义":
        "Signals to export; names from the signal definitions above",
    "选择计算方法；本例对范围内有效真实样本等权求平均，每个样本计一次":
        "Calculation method; here the valid samples in the range are averaged with equal weight, each sample once",
    "选择计算方法；本例将有效数值乘持续时间后累计，例如功率乘秒得到能量":
        "Calculation method; here valid values are multiplied by their duration and added up, for example power times seconds gives energy",
    "选择计算方法；本例按有效值持续时长加权求平均":
        "Calculation method; here the average is weighted by how long each valid value lasts",
    "选择计算范围；session整段会话，{rule: 名称}逐事件，{window: 名称}逐片段":
        "Calculation scope: session for the whole session, {rule: NAME} per event, {window: NAME} per window",
    "选择输出报文文件格式；asc为文本，blf为二进制，mf4能用测量软件打开，csv为每行一帧的表格":
        "Output frame file format: asc is text, blf is binary, mf4 opens in measurement programs, csv is a table with one frame per row",
    "选择预先组合好的规则与计算，并提供角色信号和业务参数":
        "Ready-made rule and calculation sets; give the role signals and business settings",
    "选择额外导出的数据及格式；默认结果表由运行入口提供":
        "Extra data to export and its format; the default result tables come from the run command",
    "逐项指定报文时间、ID、数据字节及标志来自哪列或哪个固定值":
        "For each item (frame time, ID, data bytes, flags), the column or fixed value it comes from",
    "配置原始或重建CAN帧的额外导出；与信号CSV分别设置":
        "Extra export of original or rebuilt CAN frames; set separately from the signal CSV",
    "配置格式版本，不是业务参数":
        "Config format version, not a business setting",
    "配置额外的信号CSV导出；null表示不启用这项额外输出":
        "Extra signal CSV export; null turns it off",
    "限制用于插值的相邻记录间隔；按允许缺测程度选择":
        "Largest gap between records used for interpolation; set it for how much missing data you accept",
    "需要输出的计算结果":
        "Calculation results to output",
}
# 行尾注释：值后至少一个空格再接“# ”；整行注释同样处理。
_COMMENT = re.compile(r'^(?P<head>.*?#\s?)(?P<text>.*)$')
# 中文与全角标点，用来判断注释是否还要换。
_CJK = re.compile('[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]')


def to_english(text):
    """把模板全文里的中文注释换成英文，键、值、缩进与注释起始列不变。

    参数:
        text (str): 已生成中文注释的模板全文。
    返回:
        tuple[str, list[str]]: 换好的全文，以及表里没有的中文注释原文（去重，按出现先后）。
    异常: 无。
    """
    out, missing = [], []
    for line in text.split('\n'):
        match = _COMMENT.match(line)
        # 只换注释部分；注释前的键与值若含中文（如用户数据）原样保留。
        if match and _CJK.search(match['text']):
            english = ENGLISH.get(match['text'])
            if english is None:
                if match['text'] not in missing:
                    missing.append(match['text'])
            else:
                line = match['head'] + english
        out.append(line)
    return '\n'.join(out), missing
