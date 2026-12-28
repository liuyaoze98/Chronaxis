"""命令结束时给人看的文本摘要（CAN-TOOLS-01/D3，BL-08）：chronaxis run、fast run、fast batch、batch run共用。

2026-12-15 | [school] liuyaoze。用户定的原则：面向用户的内容不用JSON，写成文本，每行一项、每行不要太多，
英文标签用直白的单词或短语；给程序读的仍是--format json（内容与原来的一行JSON相同）。
输入: 各命令原来打印的JSON摘要字典（同一份内容，不另外读取文件）；输出: 多行文本。
写法: 标签对齐到同一列（results.readable_text.label_lines）；结果表行数与帧数千位分隔；结果表的前几行预览只在JSON里有，
    文本里写明去哪里看；程序给出的说明（衔接方式、DBC无效码、结果状态等）原样列在note、outcome行。
约束: 只排版，不读写文件、不改变数值。
"""

from .results.readable_text import display_width, label_lines, pad, table_words

_WIDTH = len('output folder') + 2  # 各行标签对齐到同一列。
_EDITS_SHOWN = 20  # 用了取值文件时，摘要里最多列出几条改写；其余只说还有几条。
_PREVIEW = 'first rows of each table: add --format json, or open the result files'  # 文本里不列预览行时的提示。


def _value_rows(rows: list) -> list:
    """把结果行（name、value、unit、status、reason）排成对齐的几行文字。

    参数: rows (list): 结果行字典列表。返回: 文字列表，每行“名称  数值 单位  (状态: 原因)”；状态为complete时不写。异常: 无。
    """
    width = max((display_width(str(row.get('name'))) for row in rows), default=0)
    lines = []
    for row in rows:
        value = '—' if row.get('value') is None else str(row.get('value'))
        unit = f" {row['unit']}" if row.get('unit') else ''
        state = row.get('status')
        # complete是正常结果，不重复写；其余状态连同原因写在后面，提醒数值需要留意。
        tail = '' if state in (None, 'complete') else f'  ({state}' + (f": {row['reason']}" if row.get('reason') else '') + ')'
        lines.append(f"{pad(str(row.get('name')), width)}  {value}{unit}{tail}")
    return lines


def _plain_value(value: object) -> str:
    """把总计里的一项写成文字：带value与unit的对象写“数值 单位”，其余原样转文字。

    参数: value (object): 总计里的一项（含value、unit的字典，或其他值）。返回: str。异常: 无。
    """
    if isinstance(value, dict) and 'value' in value:
        return f"{value['value']}" + (f" {value['unit']}" if value.get('unit') else '')
    return str(value)


def run_text(summary: dict, messages: list) -> str:
    """chronaxis run结束时的文本。

    参数: summary (dict): 原来打印的JSON摘要（status、output、manifest、可选html_report、row_counts、files、可选exports、file_merge_notes、
            dbc_invalid_messages、state_text_messages、time_condition_messages、可选frame_edits、preview_error等）；messages (list): 各规则与计算状态的说明
            （readable_format.outcome_messages），没有时为空列表。
    返回: 多行文本。异常: 无。
    """
    files = [item for item in summary.get('files', ()) if item != summary.get('manifest')]
    # time_condition_messages：规则条件里的时间比较与执行方式（TIME-COND-01）。
    notes = (list(summary.get('file_merge_notes', ())) + list(summary.get('dbc_invalid_messages', ()))
             + list(summary.get('state_text_messages', ())) + list(summary.get('time_condition_messages', ())))
    if 'preview_error' in summary:
        notes.append('preview not available: ' + summary['preview_error'])
    exports = []
    for item in (summary.get('exports') or {}).get('items', ()):
        # 每份导出一行：种类、范围（片段号）与分析时间起止，下面逐行列出文件。
        segment = f" #{item['segment_id']}" if item.get('segment_id') is not None else ''
        span = f"  {item['interval_s'][0]} ~ {item['interval_s'][1]} s" if item.get('interval_s') else ''
        exports.append(f"{item['type']}  {item['scope']}{segment}{span}")
        exports.extend('  ' + path for path in item['files'])
    if (summary.get('exports') or {}).get('more'):
        exports.append('... more exports in the export index file')
    # 原帧导出里的改写（CAN-TOOLS-03/C2）：每条一行说明、一行计数，提醒另起一行。
    # 打开校正时（C3）：改写下注明未校正的报文，另列各报文的校验码、计数器计数与原文件核对，不符的帧超过一半时另起醒目的WARNING。
    edits, checks, warnings, edit_table = [], [], [], None
    if summary.get('frame_edits'):
        from .can_convert import EDIT_NOTE, edit_details, edit_words, table_lines, tables_of
        from .results.frame_protection import FIX_NOTE, not_corrected_text, summary_lines
        # 取值文件一次可以有几百列：用了取值文件而改写很多时，屏幕只列前面的，运行清单里列全（与转换命令相同，CAN-TOOLS-04/D1）。
        tables_used = tables_of(summary['frame_edits'])
        listed = summary['frame_edits'][:_EDITS_SHOWN] if tables_used else summary['frame_edits']
        for item in listed:
            edits += [item['text'], '  ' + edit_words(item['frames'])] + ['  ' + line for line in edit_details(item['frames'])]
            edits += ['  ' + item['note']] if item.get('note') else []
            if not_corrected_text(item):
                edits.append('  ' + not_corrected_text(item))
        if len(listed) < len(summary['frame_edits']):
            edits.append(f"... {len(summary['frame_edits']) - len(listed)} more edits; the manifest lists them all")
        edit_table = table_lines({'edit_tables': tables_used})
        checks, warnings = summary_lines(summary.get('frame_protection', ()))
        edits.append(FIX_NOTE if summary.get('frame_protection') else EDIT_NOTE)
    lines = label_lines([('status', summary.get('status')), ('output folder', summary.get('output')),
                         ('manifest', summary.get('manifest')), ('html report', summary.get('html_report')),
                         ('tables', table_words(summary.get('row_counts', {}))),
                         ('result files', files), ('exports', exports), ('edit table', edit_table), ('edits', edits), ('protection', checks), ('WARNING', warnings),
                         ('outcome', list(messages)), ('note', notes),
                         ('preview', _PREVIEW if summary.get('preview') else None)], width=_WIDTH)
    return '\n'.join(lines)


def fast_run_text(response: dict) -> str:
    """chronaxis fast run结束时的文本：结果数值直接列出。

    参数: response (dict): 原来打印的JSON（manifest_path、files、results）。返回: 多行文本。异常: 无。
    """
    files = [item for item in response.get('files', ()) if item != response.get('manifest_path')]
    lines = label_lines([('status', 'completed'), ('manifest', response.get('manifest_path')), ('result files', files),
                         ('results', _value_rows(response.get('results', [])) or 'no result rows')], width=_WIDTH)
    return '\n'.join(lines)


def _job_lines(jobs: list) -> list:
    """批量任务逐项的几行：任务号与状态一行，下面是输入、结果、清单或错误。

    参数: jobs (list): 任务摘要字典（job_id、status、plan_path、input_identity、manifest_path、error_message、可选results）。
    返回: 文字列表。异常: 无。
    """
    lines = []
    for job in jobs:
        lines.append(f"  {job.get('job_id')}  {job.get('status')}")
        lines += label_lines([('input', job.get('input_identity') or job.get('plan_path')),
                              ('results', _value_rows(job['results']) if job.get('results') else None),
                              ('manifest', job.get('manifest_path')), ('error', job.get('error_message'))],
                             indent=4, width=_WIDTH - 4)
    return lines


def fast_batch_text(response: dict) -> str:
    """chronaxis fast batch结束时的文本。

    参数: response (dict): 原来打印的JSON（status、report_path，成功时另有jobs、jobs_more、可选totals；
        中途失败时另有error）。返回: 多行文本。异常: 无。
    """
    totals = response.get('totals')
    if isinstance(totals, dict):
        totals = [f'{key}  {_plain_value(value)}' for key, value in totals.items()]
    elif isinstance(totals, list):
        totals = _value_rows(totals) if all(isinstance(item, dict) for item in totals) else [str(item) for item in totals]
    jobs = response.get('jobs', [])
    shown = f"{len(jobs)} shown" + (', more in the report' if response.get('jobs_more') else '') if 'jobs' in response else None
    lines = label_lines([('status', response.get('status')), ('report', response.get('report_path')),
                         ('error', response.get('error')), ('jobs', shown), ('totals', totals)], width=_WIDTH)
    return '\n'.join(lines + _job_lines(jobs))


def batch_text(summary: dict) -> str:
    """chronaxis batch run结束时的文本。

    参数: summary (dict): 原来打印的JSON（status、counts、output、report、可选html_report、cleanup_pending、device_label、jobs、jobs_more）。
    返回: 多行文本。异常: 无。
    """
    counts = summary.get('counts', {})
    jobs = summary.get('jobs', [])
    shown = f"{len(jobs)} shown" + (', more in the report' if summary.get('jobs_more') else '')
    lines = label_lines([('status', summary.get('status')),
                         ('counts', ', '.join(f'{key} {value}' for key, value in counts.items())),
                         ('output folder', summary.get('output')), ('report', summary.get('report')), ('html report', summary.get('html_report')),
                         ('cleanup', 'not finished, see the error above' if summary.get('cleanup_pending') else None),
                         ('jobs', shown)], width=_WIDTH)
    return '\n'.join(lines + _job_lines(jobs))
