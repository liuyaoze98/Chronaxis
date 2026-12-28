"""转换配置里只给按信号改写用的项（CAN-TOOLS-03/A1、B1）：DBC、改写与校正开关；以及“一份配置只写一种输出”。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第四节，决定见Docs/Decisions/CAN-TOOLS-03.md第1、2、15、23项。

做什么:
    - 转换配置原来不接受dbc_by_channel（转换不解码）。现在写了改写（outputs.can_frames.edits）时接受它；没写改写却写了dbc_by_channel时报错，
      说明DBC只用于解码导出（chronaxis can decode）与改写，避免以为它起了作用。
    - outputs.can_frames.fix_counter_checksum（计数器与校验码校正的开关）与protection只用于改写，没写edits时写了报错；
      打开校正时protection的检查与编码在results.frame_protection.read_protection（与分析配置共用，C3）。
    - one_output：一份配置只写一种输出（决定第23项）——can_frames写报文文件，由chronaxis can convert运行；decoded_csv、decoded_mf4写解码后的值，
      由chronaxis can decode运行；同写几样报错，写错了命令时提示该用哪个命令。转换与解码导出两个命令共用这一条检查。
输入: 来源里dbc_by_channel的原值（由调用方从来源里取下）、outputs的原对象、配置文件所在的目录。
输出: 去掉了改写各项的can_frames（交给原来的转换流程，转换计划不认得这些项），以及SignalOptions。
现状: 改写（C1）与计数器、校验码的校正（C3）都已接上：校正由FrameEditSet在套用改写之后按写出先后做（results.frame_protection）。
约束: 只读DBC定义与改写的取值文件，不读报文文件；没写这些项的转换配置，读法与结果与原来完全相同。
"""

from dataclasses import dataclass
from pathlib import Path

from .planning.checks import PlanValidationError

FRAME_SIGNAL_KEYS = ('edits', 'fix_counter_checksum', 'protection')  # outputs.can_frames里只给改写用的项，交给转换计划之前取下。
OUTPUT_KINDS = ('can_frames', 'decoded_csv', 'decoded_mf4')  # outputs里可写的几种输出，一份配置只写其中一种；后两种由can decode运行。


@dataclass(frozen=True)
class SignalOptions:
    """转换配置里改写用的项，检查过写法。

    都没写时dbcs为空、edits为空元组、其余为None。
    """

    dbcs: 'DbcChannels'  # 各通道的DBC（planning.frame_signals.DbcChannels）；没写dbc_by_channel时为空。
    edits: tuple  # results.frame_edit.EditRequest元组，按列出的先后；没写edits时为空元组。
    fix_counter_checksum: 'bool | None'  # 计数器与校验码校正的开关；没写时为None（等于false）。
    protection: object  # 打开校正时为results.frame_protection.ProtectionSet；没打开时为None。

    @property
    def active(self) -> bool:
        """是否写了改写。参数: 无。返回: bool。异常: 无。"""
        return bool(self.edits)

    def edit_set(self, intervals: tuple, starts: 'tuple | None' = None) -> 'FrameEditSet':
        """建立写出用的改写集合。

        参数: intervals (tuple): 与edits一一对应的分析时间范围；starts (tuple | None): 与edits一一对应，各时间段的起点在文件记录的时间里是多少，
            有取值表从时间段的开始算起时必须给出（两项都见results.frame_edit.FrameEditSet）。
        返回: FrameEditSet。异常: ValueError为该给starts却没给。
        """
        from .results.frame_edit import FrameEditSet
        return FrameEditSet(self.edits, intervals, protection=self.protection, starts=starts)


def one_output(outputs: object, command: str) -> None:
    """核对outputs只写了一种输出，而且这种输出由当前命令运行（决定第23项）。

    参数:
        outputs (object): 配置里outputs的原值。
        command (str): 当前命令，'convert'或'decode'。
    返回: None（outputs不是对象时不查，由调用方的结构检查报错）。
    异常: PlanValidationError为写了几种；convert遇到decoded_csv或decoded_mf4；decode遇到只有can_frames。
        两样都没写时不在这里报（由调用方按各自必填的项报缺项）。
    """
    if type(outputs) is not dict:
        return
    written = [key for key in OUTPUT_KINDS if key in outputs]
    if len(written) > 1:
        raise PlanValidationError('$.outputs', 'a config writes one kind of output: can_frames (frame files, run with chronaxis can convert), decoded_csv or decoded_mf4 '
                                  '(decoded values, run with chronaxis can decode); this config has ' + ' and '.join(written),
                                  hint=None if 'can_frames' not in written else 'to see the values after an edit, first write the edited file with chronaxis can convert, '
                                  'then run chronaxis can decode on it')
    if command == 'convert' and written and written != ['can_frames']:
        raise PlanValidationError('$.outputs.' + written[0], f'this config exports decoded values (outputs.{written[0]}); '
                                  'run it with chronaxis can decode, not chronaxis can convert')
    if command == 'decode' and written == ['can_frames']:
        raise PlanValidationError('$.outputs.can_frames', 'this config writes frame files (outputs.can_frames); run it with chronaxis can convert, '
                                  'or write outputs.decoded_csv or outputs.decoded_mf4 to export decoded values')


def read_signal_options(dbc: object, outputs: dict, base: Path, budget: 'ResourceBudget | None' = None) -> tuple:
    """核对转换配置里改写用的项，并把它们从can_frames里取下。

    参数:
        dbc (object): 来源里dbc_by_channel的原值（调用方已从来源里取下）；没写时为None。
        outputs (dict): 转换配置outputs的原对象（已核对只含can_frames；不修改）。
        base (Path): 相对路径的基准目录（配置文件所在的目录），DBC与取值文件都相对它。
        budget (ResourceBudget | None): 改写的取值文件里的点计入它的内存额度；None时按省略execution.memory_budget_bytes的额度。
    返回: (can_frames, SignalOptions)：can_frames去掉了edits、fix_counter_checksum、protection（新dict；不是对象时原样返回，
        由调用方报错）。
    异常: PlanValidationError为没写edits却写了fix_counter_checksum或protection；fix_counter_checksum不是true或false；
        没写edits却写了dbc_by_channel；DBC读不了；改写的写法或信号位置不对；校正的写法不对（见results.frame_protection.read_protection）。
    检查的先后: 先查这些项是否放对了地方（不加载DBC），再加载DBC，最后逐条查改写。
    """
    from .planning.frame_signals import DbcChannels, load_dbc_channels
    from .results.frame_edit import read_edits
    frames = outputs.get('can_frames')
    written = {}
    if type(frames) is dict:
        written = {key: frames[key] for key in FRAME_SIGNAL_KEYS if key in frames}
        frames = {key: item for key, item in frames.items() if key not in FRAME_SIGNAL_KEYS}
    for key in ('fix_counter_checksum', 'protection'):
        # 校正只用于改写（决定第15项）：没写edits时写了这两项（包括写false）都报错。
        if key in written and 'edits' not in written:
            raise PlanValidationError(f'$.outputs.can_frames.{key}', f'{key} is only used when signals are edited (outputs.can_frames.edits), '
                                      'and this config has no edits', hint=f'delete {key}, or write edits')
    fix = written.get('fix_counter_checksum')
    if 'fix_counter_checksum' in written and type(fix) is not bool:
        raise PlanValidationError('$.outputs.can_frames.fix_counter_checksum', 'must be true or false')
    where = '$.sources[0].dbc_by_channel'
    if dbc is not None and 'edits' not in written:
        # 决定第1项：DBC只用于解码导出与改写；写了却用不上时报错，避免以为它起了作用。
        raise PlanValidationError(where, 'a DBC is only used to export decoded values (chronaxis can decode) and to edit signals '
                                  '(outputs.can_frames.edits); this config has no edits, and converting frames needs no DBC',
                                  hint='delete dbc_by_channel, or write edits')
    dbcs = load_dbc_channels(dbc, base, where) if dbc is not None else DbcChannels((), where)
    edits = read_edits(written['edits'], '$.outputs.can_frames.edits', dbcs, base=base, budget=budget) if 'edits' in written else ()
    # 计数器与校验码的校正（C3）：开关为true时编出各报文的位置与算法；改写都查过以后再查，才能核对改写有没有改到计数器、校验码本身。
    from .results.frame_protection import read_protection
    protection = read_protection(written.get('protection'), '$.outputs.can_frames', dbcs, fix, edits, 'protection' in written) if edits else None
    return frames, SignalOptions(dbcs, edits, fix, protection)

