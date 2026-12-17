"""将已计算的时间、状态和质量格式化为可读文字，不改变计算结果。

输入为精简结果的标量，输出为CSV单元格或清单说明。整数纳秒用整数运算
转换为十进制秒，不经过浮点，不补造日期。此模块无文件和输入读取副作用。
"""

# 系统词汇集中维护；业务名称、表达式和普通结果数值不翻译或舍入。
STATES = {
    'complete': 'complete', 'partial': 'partial', 'indeterminate': 'indeterminate',
    'closed': 'ended', 'interrupted': 'data interrupted',
    'truncated': 'still active when the data ended', 'timeout': 'timed out',
    'point': 'instant', 'empty': 'empty window', 'matched': 'responded',
    'no_response': 'no response in time', 'true': 'condition met', 'unknown': 'condition unknown',
}
REASONS = {
    'ok': '', 'partial_coverage': 'only the valid part counted', 'partial_input': 'input only partly valid',
    'insufficient_coverage': 'not enough valid data', 'no_observation': 'no data',
    'zero_length_window': 'zero-length range', 'calculation_failed': 'calculation failed',
    'empty_selection': 'condition known, no data selected', 'unknown_selection': 'cannot tell which data were selected',
    'no_samples': 'no usable samples', 'no_valid_selected_data': 'no valid data in the selected range',
    'insufficient_samples': 'too few valid samples for the chosen degrees of freedom',
    'no_evaluations': 'no frames used', 'contributed': 'counted',
    'missing_input': 'input missing', 'condition_false': 'condition not met, skipped',
    'evaluation_error': 'calculation failed, skipped', 'nonfinite_input': 'input not a finite number, skipped',
    'observed': 'observed', 'estimated': 'estimated', 'missing': 'missing',
    'missing_right': 'no sample after', 'sufficient': 'coverage met',
}
QUALITY = ((1, 'missing'), (2, 'expired'), (4, 'decode failed'), (8, 'not a finite number'),
           (16, 'out of range'), (32, 'estimated'), (64, 'overflow'),
           (128, 'precision loss'), (256, 'math domain error'))
OUTCOMES = {
    'no_observation': 'no data', 'insufficient_data': 'not enough data to tell whether an event happened',
    'events_found': 'events found', 'duration_not_met': 'the condition held, but not long enough',
    'condition_not_met': 'the condition never held in the data', 'no_event': 'no event',
}


def seconds(value):
    """精确转换纳秒，不产生第二套时间值。

    参数: value为整数纳秒或None。返回: 最多9位小数的秒文本；None为空字符串。
    异常: TypeError为非整数输入；不接受bool或浮点纳秒。
    """
    if value is None:
        return ''
    if type(value) is not int:
        raise TypeError('Readable time must be integer nanoseconds')
    # 负时间使用绝对值拆分，避免Python负整数除法改变小数部分。
    whole, fraction = divmod(abs(value), 1_000_000_000)
    text = str(whole) + (('.' + f'{fraction:09d}'.rstrip('0')) if fraction else '')
    return ('-' if value < 0 else '') + text


def quality_text(value):
    """翻译已设置质量位，0不声称数据绝对正确。

    参数: value为质量整数。返回: 英文原因，以分号分隔；0为空。
    异常: 类型错误传播；未知位明确保留提示，不能静默丢失。
    """
    parts = [text for mask, text in QUALITY if int(value) & mask]
    remainder = int(value) & ~sum(mask for mask, _ in QUALITY)
    if remainder:
        parts.append(f'unknown quality flags {remainder}')
    return '; '.join(parts)


def percent_text(ratio):
    """把0—1比例写成百分数文字。参数: ratio为float。返回: 如“99.93%”，向下截到两位小数。异常: 无。"""
    from math import floor
    return f'{floor(float(ratio) * 10000) / 100:.2f}%'


def explanation(row):
    """合并一项结果的必要原因和质量，不把普通ok当作诊断。

    参数: row为已校验平坦字段。返回: 英文说明。异常: 缺失字段错误传播。
    """
    reason = row.get('reason', '')
    parts = [REASONS.get(reason, reason), quality_text(row['quality'])]
    # 部分有效结果写出有效覆盖率（FIX-RIGID-02/A1）；向下截到0.01%，不把99.996%写成100%。
    if row.get('coverage') not in (None, ''):
        parts[0] += ' (valid coverage ' + percent_text(row['coverage']) + ')'
    if row.get('coverage_status') == 'indeterminate':
        parts.append('coverage below the required level')
    return '; '.join(dict.fromkeys(part for part in parts if part))


def outcome_messages(outcome):
    """解释同次分析的轻量概况，不额外寻找未知区间。

    参数: outcome为AnalysisOutcome或None。返回: 每规则一条说明的列表。
    异常: 无；有未知与已有完整事件可以同时出现。
    """
    if outcome is None:
        return []
    messages = []
    for item in outcome.rules:
        text = f'{item.rule_id}: {OUTCOMES[item.status]} ({item.event_count})'
        if item.has_unknown:
            text += '; the condition was unknown elsewhere in the data, which does not change the status of the events written'
        if item.unobserved_signals:
            text += '; no data for: ' + ', '.join(item.unobserved_signals)
        messages.append(text)
    # 部分有效结果的最低有效覆盖率（FIX-RIGID-02/A1）。
    if outcome.lowest_coverage is not None:
        messages.append(f'Calculations: {outcome.partial} partial, lowest valid coverage {percent_text(outcome.lowest_coverage)}; '
                        'status rules are unchanged. Coverage is the share of the range where data are valid and the condition is known')
    return messages
