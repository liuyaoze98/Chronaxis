"""将结果流关联成可直接阅读的CSV，不重新读取或计算输入。

事件、窗口及计算的既有排序不同，先用临时SQLite索引关联，再逐行发布。
索引只有本次结果，固定缓存、禁止mmap、写前预付页面；关闭后删除，不发布
原表副本。CSV、JSONL旧路径不调用本模块。所有权保存在AnalysisResult供失败恢复。
"""

# SQLite属于Python标准库；只创建本次发布目录中的私有临时文件。
import csv
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from itertools import chain
from math import ceil
from .budget import _reserve_owned_ram, _release_owned_ram, _close_file_handle
from .errors import ResultFormatError
from .summary import summary_fields
from .readable_format import STATES, REASONS, seconds, explanation, quality_text

IDENTITY = ('dataset_id', 'entity_id', 'session_id')
LABELS = ('Dataset', 'Entity', 'Session')
REPORT_TABLES = ('calculations', 'events', 'segments', 'sequences', 'aggregations')  # HTML报告里列出的结果表；逐条明细不列。
SCOPES = {'session': 'session', 'event': 'event', 'segment': 'window'}  # 计算范围在可读结果与报告里的说法。
EVENT_REPORT = 'event_report.txt'  # 请求事件报告时另写的文本；发布时与其他结果文件共用同一个时间后缀。
FILES = {'events': 'event_results.csv', 'segments': 'window_results.csv', 'calculations': 'session_results.csv',
         'sequences': 'pair_results.csv', 'selections': 'selection_results.csv', 'aggregations':'aggregation_results.csv',
         'contributions': 'contributions.csv', 'input_trace': 'input_trace.csv'}


def _json(value):
    """编码临时索引值。参数: 平坦字段。返回: JSON文本。异常: 非有限值拒绝。"""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


class ReadableWriter:
    """拥有单次发布的关联索引及有限列定义；close可重试，不拥有输入或正式结果。"""

    def __init__(self, owner, directory, iterator_factory, report: 'RunReport | None' = None, publish: bool = True):
        """仅安装可恢复字段，资源在prepare取得。

        参数: owner为AnalysisResult，directory为本次临时目录，iterator_factory为结果游标；
            report (RunReport | None): 要写HTML报告时的收集对象，整理结果的同一遍里把每个事件与不完整的计算交给它；不写报告时为None；
            publish (bool): 是否写出可读结果表；选了平坦表、只为报告整理一遍时为False，这时一个文件也不写。
        返回: 未准备的writer。异常: 无文件副作用。
        """
        self.owner, self.directory, self.iterator_factory = owner, directory, iterator_factory
        self.report, self.publish = report, publish
        self.path = directory / '.readable-index.sqlite'
        self.connection = None
        self._pending_reader = None
        self._pending_output = None
        self._budget = owner.spool.budget
        self._held_cost = self._ram_cost = 0
        self.pages = 0
        self.closed = False
        self.metrics = {'session': {}, 'event': {}, 'segment': {}}
        self.counts, self.infos = {}, {}
        self.confirmation = False
        self.origins = {}
        # 跳转规则补写两列所需的时间差：规则名到(跳转时刻晚于开始的纳秒数, 最后一次更新早于跳转时刻的纳秒数或None)。
        self.jumps = {}
        # 事件表在原有列之后按需追加的列名；没有相应的跳转规则时为空，事件表与原来逐字节相同。
        self.jump_columns = []
        # 请求事件报告时：按规则把时刻归到文件的定位器，以及事件表再追加的三列；没有请求时为None与空。
        self.locator = None
        self.report_columns = []
        self.quality_handle = None
        self.coverage = None

    def _execute(self, sql, values=(), size=0):
        """写前预留SQLite页面，上限由数据库本身强制执行。

        参数: sql/values为受控语句，size为本条JSON字符数。返回: cursor。
        异常: 配额、SQL、IO或取消传播。预留包含B树分裂余量，不按总行数预占RAM。
        """
        # page_count包含事务中已分配页；保守覆盖UTF8值、索引键及B树分裂。
        count = self.connection.execute('PRAGMA page_count').fetchone()[0]
        needed = count + 16 + ceil(size * 12 / 4096)
        if needed > self.pages:
            self._budget.reserve_spool((needed - self.pages) * 4096)
            self.pages = needed
            self.connection.execute(f'PRAGMA max_page_count={needed}')
        return self.connection.execute(sql, values)

    @contextmanager
    def _reader(self, table, *, indexed=False):
        """拥有一次结果流或索引游标，关闭失败留给writer重试。

        参数: table为当前表；indexed选择自有SQLite游标，默认结果流。
        返回: 上下文中的可迭代读者。异常: 读错优先，关闭错附记；恢复owner保留。
        """
        if self._pending_reader is not None:
            raise RuntimeError('Readable results still have an open cursor; retry closing first')
        reader = failure = None
        try:
            reader = (self.connection.execute('SELECT n,payload FROM objects WHERE kind=? ORDER BY n', (table,))
                      if indexed else self.iterator_factory(self.owner, table))
            self._pending_reader = reader
            yield reader
        except GeneratorExit:
            # 主动结束生成器时，关闭失败必须让调用方看到，不能吞掉资源错误。
            raise
        except BaseException as error:
            failure = error
            raise
        finally:
            try:
                if reader is not None:
                    reader.close()
            except BaseException as cleanup:
                target = cleanup if failure is None else failure
                target.readable_cleanup_owner = self
                if failure is None:
                    raise
                failure.add_note('Cleaning up the readable result cursor also failed: ' + type(cleanup).__name__)
            else:
                self._pending_reader = None
            finally:
                # 仍未关闭的资源保存在明确owner；错误帧不再另持一份游标引用。
                reader = failure = None

    @contextmanager
    def _output(self, path):
        """持有唯一输出句柄，写入与关闭同时失败时保留原写入错误。

        参数: path为本次新CSV路径。返回: 独占创建的二进制句柄。
        异常: 原写入错误优先；未关闭句柄归writer，关闭可以重试。
        """
        if self._pending_output is not None:
            raise RuntimeError('Readable results still have an open output; retry closing first')
        handle = failure = None
        try:
            handle = path.open('xb')
            self._pending_output = handle
            yield handle
        except BaseException as error:
            failure = error
            raise
        finally:
            try:
                if handle is not None:
                    _close_file_handle(handle)
            except BaseException as cleanup:
                original = cleanup if failure is None else failure
                original.readable_cleanup_owner = self
                if failure is None:
                    raise
                failure.add_note('Closing the readable CSV output also failed: ' + type(cleanup).__name__)
            finally:
                if handle is not None and handle.closed:
                    self._pending_output = None
                handle = failure = None

    def _rows(self, table):
        """按原游标逐条读已计算结果，保持严格解析和真实关闭。

        参数: table为启用表。返回: 平坦字段生成器。异常: 读取/校验/关闭错误传播。
        """
        row = fields = diagnostic = None
        try:
            with self._reader(table) as iterator:
                count = 0
                for row in iterator:
                    count += 1
                    fields = summary_fields(row)
                    # 显式质量诊断仍随唯一必要读取得到，不另扫一遍结果。
                    if self.quality_handle is not None:
                        state_field = {'selections': 'selection', 'contributions': 'reason',
                                       'input_trace': 'record_type'}.get(table, 'status')
                        key = table + ':' + fields[state_field]
                        self.coverage[key] = self.coverage.get(key, 0) + 1
                        diagnostic = {key: fields[key] for key in ('sequence', *IDENTITY, 'quality', state_field)}
                        diagnostic['table'] = table
                        self.quality_handle.write(_json(diagnostic) + '\n')
                    yield fields
                if count != self.owner.spool.counts.get(table, 0):
                    raise ResultFormatError('The readable export row count does not match the temporary files')
        finally:
            # 生成器结束或出错后，不让本层异常帧保留刚读出的行。
            row = fields = diagnostic = iterator = None

    def prepare(self):
        """建立必要关联和列定义，不读取原始日志。

        参数: 无。返回: None。异常: 重复身份、重复指标、配额/IO传播。
        """
        if not any(self.owner.spool.counts.get(table, 0) for table in ('events', 'segments', 'sequences', 'calculations')):
            # 只有逐条明细或全空结果时没有关联消费者，连空索引也不创建。
            self.confirmation = True
            return
        _reserve_owned_ram(self, 262144, '_ram_cost')
        # 禁止系统临时排序文件和mmap；后续查询只走已声明索引。
        self._budget.reserve_spool(65536)
        self.pages = 16
        self.connection = sqlite3.connect(self.path, isolation_level=None)
        self.connection.execute('PRAGMA page_size=4096')
        self.connection.execute('PRAGMA max_page_count=16')
        self.connection.execute('PRAGMA cache_size=-64')
        self.connection.execute('PRAGMA mmap_size=0')
        self.connection.execute('PRAGMA journal_mode=OFF')
        self.connection.execute('PRAGMA synchronous=OFF')
        self.connection.execute('PRAGMA temp_store=MEMORY')
        self._execute('CREATE TABLE objects(kind TEXT,d TEXT,e TEXT,s TEXT,id TEXT,n INTEGER,payload TEXT,'
                      'PRIMARY KEY(kind,d,e,s,id),UNIQUE(kind,n)) WITHOUT ROWID')
        self._execute('CREATE TABLE metrics(d TEXT,e TEXT,s TEXT,scope TEXT,parent TEXT,name TEXT,payload TEXT,'
                      'PRIMARY KEY(d,e,s,scope,parent,name)) WITHOUT ROWID')
        self.connection.execute('BEGIN')
        # 每表编号来自既有稳定结果排序，不截短哈希，也不跨会话错联。
        for table in ('events', 'segments', 'sequences', 'calculations'):
            if table not in self.owner.spool.tables:
                continue
            for number, row in enumerate(self._rows(table), 1):
                payload = _json(row)
                identity = tuple(row[name] for name in IDENTITY)
                if table == 'calculations':
                    if self.report is not None and row['status'] != 'complete':
                        # 原因里不带覆盖率的数，报告才能把同样的情况合成一行；最低的覆盖率另列。
                        self.report.add_incomplete(row, row['calculation_id'], SCOPES[row['scope']], STATES[row['status']], explanation(dict(row, coverage=None)))
                    name, scope = row['calculation_id'], row['scope']
                    definition = (row['unit'], row['operation'])
                    if scope != 'session':
                        self._number('events' if scope == 'event' else 'segments', row, row['parent_id'])
                    if name not in self.metrics[scope]:
                        _reserve_owned_ram(self, 2048 + 64 * (len(name) + len(row['unit'])), '_ram_cost')
                        self.metrics[scope][name] = definition
                    elif self.metrics[scope][name] != definition:
                        raise ResultFormatError('Calculations with the same name have different units or operators')
                    self._execute('INSERT INTO metrics VALUES(?,?,?,?,?,?,?)',
                                  (*identity, scope, row['parent_id'] or '', name, payload), len(payload))
                    # session本身也是关联对象；多项指标只建立一次会话结果行。
                    if scope == 'session':
                        self._execute('INSERT OR IGNORE INTO objects VALUES(?,?,?,?,?,?,?)',
                                      ('calculations', *identity, '', number, _json(dict(zip(IDENTITY, identity)))), len(payload))
                else:
                    key = {'events': 'event_id', 'segments': 'segment_id', 'sequences': 'result_id'}[table]
                    self._execute('INSERT INTO objects VALUES(?,?,?,?,?,?,?)',
                                  (table, *identity, row[key], number, payload), len(payload))
        # 一次发布共用事务，避免每条结果触发一次磁盘提交；缓存与页面上限仍逐次生效。
        self.connection.execute('COMMIT')
        self.confirmation = bool({'sequences', 'segments'} & set(self.owner.spool.tables)) or not self.metrics['event'] or any(
            operation != 'integral' for _, operation in self.metrics['event'].values())
        if not self.confirmation:
            # 同一计划可能还有独立事件；不能因别的规则做了积分就隐藏其确认时刻。
            self.confirmation = self.connection.execute(
                "SELECT 1 FROM objects o WHERE o.kind='events' AND NOT EXISTS "
                "(SELECT 1 FROM metrics m WHERE m.d=o.d AND m.e=o.e AND m.s=o.s "
                "AND m.scope='event' AND m.parent=o.id) LIMIT 1").fetchone() is not None

    def _number(self, kind, row, identifier):
        """将完整父ID映射为本次表编号，缺失关系直接报错。

        参数: kind为events/segments，row含完整身份，identifier可为None。
        返回: 编号或空字符串。异常: ResultFormatError为悬空父关联。
        """
        if identifier is None:
            return ''
        if self.connection is None:
            raise ResultFormatError('Readable output is missing a parent result')
        found = self.connection.execute('SELECT n FROM objects WHERE kind=? AND d=? AND e=? AND s=? AND id=?',
                                        (kind, *(row[k] for k in IDENTITY), identifier)).fetchone()
        if found is None:
            raise ResultFormatError(f'Readable output is missing a {kind} parent result; the link cannot be dropped silently')
        return found[0]

    def _metric_columns(self, scope):
        """创建已付预算的有限指标列。参数: scope。返回: 列名列表。异常: 无。"""
        columns = []
        for name, (unit, operation) in self.metrics[scope].items():
            # min_time是时间范围内最小值，不是最小时刻；指标单位必须原样保留。
            columns.extend((f'{name} ({unit})', f'{name} status', f'{name} note'))
        return columns

    def _statistics_start(self, row: dict) -> int:
        """返回本事件指标实际统计的起点。参数: row为事件行。返回: 纳秒整数。异常: 无。

        起点由规则的selection_origin决定，结束时间与事件相同；规则不在清单登记内时与事件开始一致。
        """
        return row['confirmed_ns'] if self.origins.get(row['rule_id']) == 'confirmed' else row['start_ns']

    def _metric_values(self, scope, row, parent):
        """按同一完整身份取指标，未产生的指标不伪装为完整或零。

        参数: scope/row/parent定位范围。返回: 有限单行列表。异常: 关联/JSON错误传播。
        """
        values = []
        for name, (unit, operation) in self.metrics[scope].items():
            found = self.connection.execute('SELECT payload FROM metrics WHERE d=? AND e=? AND s=? AND scope=? AND parent=? AND name=?',
                (*(row[k] for k in IDENTITY), scope, parent or '', name)).fetchone()
            if found is None:
                values.extend(('', 'not applicable', ''))
                continue
            metric = json.loads(found[0])
            value = metric['value']
            values.extend((value, STATES.get(metric['status'], metric['status']), explanation(metric)))
        return values

    def _jump_values(self, row: dict) -> list:
        """给出事件表追加列的取值。

        参数: row为事件的平坦字段。返回: 先是与jump_columns等长的取值：跳转时刻＝开始时刻加上规则的前保持时长；
            最后一次更新＝跳转时刻减去检测器量出的有效期。不是跳转规则的行，或该项不适用时为空文本。
            请求了事件报告时再接三项：持续时间、开始时刻所在的文件、文件内时间。
        异常: 无。只用事件已有的开始时刻和规则参数计算，不读取输入。
        """
        if not self.jump_columns and self.locator is None:
            return []
        jump, gap = self.jumps.get(row['rule_id'], (None, None))
        moment = None if jump is None else row['start_ns'] + jump
        values = {'Jump (s)': seconds(moment),
                  'Last update (s)': seconds(None if moment is None or gap is None else moment - gap)}
        result = [values[name] for name in self.jump_columns]
        if self.locator is not None:
            # 事件报告打开时的三列：持续时间是结束减开始（点事件没有）；开始时刻所在的文件与文件内时间。
            where = self.locator.position(row['rule_id'], row['start_ns'])
            result += ['' if row['end_ns'] is None else seconds(row['end_ns'] - row['start_ns']), where[0], where[1]]
        return result

    def _base(self, table, row, number):
        """形成业务列，保留事件/窗口/配对不同含义。

        参数: table、平坦row、本次number。返回: 单行列表。异常: 悬空关联传播。
        """
        if table == 'calculations':
            return self._metric_values('session', row, '')
        if table == 'events':
            values = [number, row['rule_id'], seconds(row['start_ns'])]
            if self.confirmation:
                values.append(seconds(row['confirmed_ns']))
            values.extend((seconds(row['end_ns']), STATES[row['status']], quality_text(row['quality'])))
            metrics = self._metric_values('event', row, row['event_id'])
            if not self.metrics['event']:
                return values + metrics + self._jump_values(row)
            # 没有本事件指标的行（例如同一表中的其他规则）不填统计起点。
            counted = any(state != 'not applicable' for state in metrics[1::3])
            return values + metrics + [seconds(self._statistics_start(row)) if counted else ''] + self._jump_values(row)
        if table == 'segments':
            return [number, row['window_id'], seconds(row['start_ns']), seconds(row['end_ns']),
                    STATES[row['status']], ', '.join(str(self._number('events', row, p)) for p in row['parent_event_ids']),
                    quality_text(row['quality'])] + self._metric_values('segment', row, row['segment_id'])
        return [number, row['rule_id'], self._number('events', row, row['request_id']),
                self._number('events', row, row['response_id']), seconds(row['decided_ns']), seconds(row['delay_ns']),
                STATES[row['status']], quality_text(row['quality'])]

    def _write(self, table, columns, rows, also: 'Callable | None' = None):
        """借用行流写最终CSV，并随写计算显式请求的摘要。

        参数: table/columns/rows为本次有限列和借用的流；不关闭调用者的rows；
            also (Callable | None): 每写完一行，把这一行的各格再交给它（HTML报告的结果表）；None时不交。
        返回: 路径。异常: 编码、IO或取消原样传播；仅清理本层编码缓冲。
        """
        path = self.directory / FILES[table]
        digest = hashlib.sha256() if self.owner.metadata.integrity_diagnostics else None
        count, size = 0, 0
        buffer = writer = values = payload = failure = None
        try:
            # BOM使Windows表格软件能识别中文；chain不把关闭操作转发给借用流。
            with self._output(path) as handle:
                header = b'\xef\xbb\xbf'
                handle.write(header)
                size += len(header)
                if digest is not None:
                    digest.update(header)
                import io
                buffer = io.StringIO(newline='')
                writer = csv.writer(buffer)
                for index, values in enumerate(chain((columns,), rows)):
                    buffer.seek(0)
                    buffer.truncate(0)
                    writer.writerow(values)
                    payload = buffer.getvalue().encode('utf-8')
                    if handle.write(payload) != len(payload):
                        raise OSError('The readable CSV was not written completely')
                    size += len(payload)
                    if digest is not None:
                        digest.update(payload)
                    if index:
                        count += 1
                        if also is not None:
                            also(values)
            self.counts[table] = count
            info = dict(name=path.name, bytes=size)
            if digest is not None:
                info['sha256'] = digest.hexdigest()
            self.infos[path.name] = info
            return path
        except BaseException as exc:
            failure = exc
            raise
        finally:
            # traceback可以继续保留本帧，但不继续持有整行和CSV缓冲；rows由调用方拥有。
            rows = columns = values = payload = writer = also = None
            try:
                if buffer is not None:
                    buffer.close()
            except BaseException as cleanup:
                if failure is None:
                    raise
                failure.add_note('Cleaning up the readable CSV buffer also failed: ' + type(cleanup).__name__)
            finally:
                buffer = failure = None

    def _write_owned_rows(self, table, columns, *, detail=False):
        """写入本对象刚创建的行流，成功、失败或取消后结束该流。

        参数: table/columns定位本次表；detail选择明细流，默认主表。
        返回: 已写路径的tuple；只为报告整理时一个文件也不写，为空。异常: 原写入异常优先；关闭失败由原游标/父结果继续承担。
        """
        rows = failure = also = None
        try:
            if self.report is not None and table in REPORT_TABLES:
                also = self.report.begin_table(table, columns)
            rows = self._detail_rows(table) if detail else self._main_rows(table)
            if self.publish:
                return (self._write(table, columns, rows, also),)
            for values in rows:
                also(values)
            return ()
        except BaseException as exc:
            failure = exc
            raise
        finally:
            try:
                if rows is not None:
                    rows.close()
            except BaseException as cleanup:
                if failure is None:
                    raise
                failure.add_note('Cleaning up the readable result row stream also failed: ' + type(cleanup).__name__)
            finally:
                rows = failure = columns = also = values = None

    def write(self, quality_handle=None, coverage=None):
        """发布全部关联主表；明细由后续专门分支逐条处理。只为报告整理时照样逐行走一遍，但不写任何文件。

        参数: quality_handle/coverage为显式质量诊断，默认不生成。返回: 路径tuple。
        异常: 关联/预算/IO错误传播。
        """
        self.quality_handle, self.coverage = quality_handle, coverage
        self.origins = dict(self.owner.metadata.selection_origins)
        times = self.owner.metadata.transition_times
        self.jumps = {rule: (jump, gap) for rule, jump, _, _, gap in times}
        # 配置里有结果为一段或检测掉线的跳转规则才有Jump列，有检测掉线的规则才有Last update列；与本次有没有事件无关。
        # 只有结果是一个时刻的普通跳转规则时不加列：它的跳转时刻就是Start (s)。
        self.jump_columns = ((['Jump (s)'] if any(span or lost for _, _, span, lost, _ in times) else [])
                             + (['Last update (s)'] if any(lost for _, _, _, lost, _ in times) else []))
        if self.owner.metadata.event_report is not None:
            from .event_report import _Locator
            self.locator = _Locator(self.owner.metadata.event_report)
            self.report_columns = ['Duration (s)', 'Start file', 'Start time in file (s)']
        identity = self.owner.spool.identity_summary or (None, None, None)
        self.varying = tuple(index for index, value in enumerate(identity) if value is None)
        if self.report is not None:
            self.report.varying = tuple((IDENTITY[index], LABELS[index]) for index in self.varying)
        self.prepare()
        paths = []
        columns = {
            'calculations': self._metric_columns('session'),
            'events': ['Event no.', 'Rule', 'Start (s)'] + (['Confirmed (s)'] if self.confirmation else [])
                + ['End (s)', 'Status', 'Note'] + self._metric_columns('event')
                + (['Statistics start (s)'] if self.metrics['event'] else []) + self.jump_columns + self.report_columns,
            'segments': ['Window no.', 'Window', 'Start (s)', 'End (s)', 'Status', 'Event no.', 'Note']
                + self._metric_columns('segment'),
            'sequences': ['Pair no.', 'Rule', 'Request event no.', 'Response event no.', 'Decided at (s)', 'Delay (s)', 'Status', 'Note'],
        }
        for table in ('events', 'segments', 'calculations', 'sequences'):
            if table not in self.owner.spool.tables:
                continue
            if table == 'calculations' and not self.metrics['session']:
                continue
            paths += self._write_owned_rows(table, [LABELS[i] for i in self.varying] + columns[table])
        # 明细无需重排或宽表聚合，直接从原暂存逐行写出，不进入SQLite索引。
        detail_columns = {
            'aggregations': ['Aggregation','Group','Result','Unit','Status','Reason','Candidates','Used','Excluded by definition','Excluded by quality',
                             'Partial values used','Matched','Timed out','Not enough data','Pending','All found','Quality note'],
            'selections': ['Calculation', 'Scope', 'Event no.', 'Time (s)', 'Value', 'Unit', 'Value status', 'Selection status', 'Note'],
            'contributions': ['Calculation', 'Source', 'Record no.', 'Evaluation no.', 'Contribution', 'Note'],
            'input_trace': ['Source', 'Record no.', 'Time (s)', 'Record type', 'Input location', 'Field value', 'Note'],
        }
        for table, names in detail_columns.items():
            # 逐条明细可能有几百万行，报告不列它们，只为报告整理时跳过。
            if table in self.owner.spool.tables and (self.publish or table in REPORT_TABLES):
                paths += self._write_owned_rows(table, [LABELS[i] for i in self.varying] + names, detail=True)
        if self.locator is not None:
            paths.append(self._write_event_report())
        return tuple(paths)

    def _report_events(self):
        """按事件表的编号次序逐个给出(编号, 事件字段)；每次调用从头读一遍索引，不把事件留在内存里。

        参数: 无。返回: 生成器；本次没有任何事件时不产生内容。异常: 索引读取或JSON错误原样传出。
        """
        payload = None
        try:
            if self.connection is None or 'events' not in self.owner.spool.tables:
                return
            with self._reader('events', indexed=True) as cursor:
                for number, payload in cursor:
                    yield number, json.loads(payload)
        finally:
            payload = cursor = None

    def _write_event_report(self):
        """写出事件报告文本（EVENT-REPORT-01），内容全部取自本次已算好的事件与随结果保存的事实，不读输入日志。

        参数: 无。返回: 报告路径。异常: 编码、IO或取消原样传播。文件按UTF-8带BOM写，与CSV相同；
            文件信息登记到infos，随清单发布；请求了完整性摘要时随写计算。
        """
        from .event_report import write_event_report
        metadata = self.owner.metadata
        path = self.directory / EVENT_REPORT
        digest = hashlib.sha256() if metadata.integrity_diagnostics else None
        size = 0
        outcome = metadata.analysis_outcome
        outcomes = {} if outcome is None else {item.rule_id: (item.status, item.event_count) for item in outcome.rules}
        with self._output(path) as handle:
            class _Text:
                """把文字编码后写进二进制句柄并累计字节数。"""

                @staticmethod
                def write(text: str) -> int:
                    """写一段文字。参数: text为要写的文字。返回: 字符数。异常: 没写全时OSError。"""
                    nonlocal size
                    payload = text.encode('utf-8')
                    if handle.write(payload) != len(payload):
                        raise OSError('The event report was not written completely')
                    size += len(payload)
                    if digest is not None:
                        digest.update(payload)
                    return len(text)
            _Text.write('\ufeff')
            write_event_report(_Text, software=metadata.software_version, facts=metadata.event_report,
                               outcomes=outcomes, jumps=self.jumps, events=self._report_events)
        info = dict(name=path.name, bytes=size)
        if digest is not None:
            info['sha256'] = digest.hexdigest()
        self.infos[path.name] = info
        return path

    def _detail_rows(self, table):
        """直接输出请求的明细，保留未知、值类型及必要定位。

        参数: table为明细表。返回: 有界CSV行。异常: 缺失父对象或原读取错误。
        """
        rows = row = values = failure = None
        try:
            rows = self._rows(table)
            for row in rows:
                if table == 'aggregations':
                    values=[row['aggregation_id'],_json(dict(zip(row['group_keys'],row['group_values']))),
                            row['value'],row['unit'],{'complete':'complete','partial':'partial','indeterminate':'indeterminate','empty':'empty'}[row['status']],
                            {'ok':'ok','partial_population':'not all items found','no_observation':'no data','insufficient_data':'not enough data',
                             'empty_population':'no values','insufficient_count':'too few samples','numeric_error':'value cannot be determined'}[row['reason']],
                            row['candidate_count'],row['included_count'],row['definition_excluded_count'],row['quality_excluded_count'],
                            row['included_partial_count'],row['matched_count'],row['timeout_count'],row['insufficient_observation_count'],
                            row['pending_count'],'yes' if row['discovery_complete'] else 'no',quality_text(row['quality'])]
                    if self.report is not None and row['status'] != 'complete':
                        self.report.add_incomplete(row, row['aggregation_id'], 'group', values[4], '; '.join(filter(None, (values[5], values[-1]))))
                elif table == 'selections':
                    scope = row['scope']
                    parent = '' if scope == 'session' else self._number(
                        'events' if scope == 'event' else 'segments', row, row['parent_id'])
                    values = [row['calculation_id'], SCOPES[scope],
                              parent, seconds(row['time_ns']), row['value'], row['unit'],
                              'valid' if row['valid'] else 'invalid', STATES[row['selection']], explanation(row)]
                elif table == 'contributions':
                    values = [row['calculation_id'], row['source'], row['original_sequence'], row['evaluation_index'],
                              row['value'], explanation(row)]
                else:
                    kinds = {'decoded_message': 'decoded frame', 'signal_sample': 'signal sample', 'signal_clock': 'signal time'}
                    values = [row['source'], row['original_sequence'], seconds(row['time_ns']), kinds[row['record_type']],
                              row['locator'], row['values_json'], quality_text(row['quality'])]
                yield [row[IDENTITY[i]] for i in self.varying] + values
        except GeneratorExit:
            # 外层主动关闭时，内部关闭错误仍须传回实际所有者。
            raise
        except BaseException as exc:
            failure = exc
            raise
        finally:
            try:
                if rows is not None:
                    rows.close()
            except BaseException as cleanup:
                if failure is None:
                    raise
                failure.add_note('Cleaning up the readable detail input also failed: ' + type(cleanup).__name__)
            finally:
                rows = row = values = failure = None

    def _main_rows(self, table):
        """按索引顺序产生一行，查询不在RAM排序全表。

        参数: table为主表。返回: CSV行生成器。异常: JSON/关联错误。
        """
        payload = row = None
        try:
            if self.connection is None:
                return
            with self._reader(table, indexed=True) as cursor:
                for number, payload in cursor:
                    row = json.loads(payload)
                    if table == 'events' and self.report is not None:
                        self.report.add_event(row)
                    yield [row[IDENTITY[i]] for i in self.varying] + self._base(table, row, number)
        finally:
            # 生成器结束或出错后，不让本层异常帧保留刚读出的行。
            payload = row = cursor = None

    def presentation(self):
        """仅返回共同身份和必要使用说明，不增加ID映射副本。

        参数: 无。返回: 清单字典。异常: 无。
        """
        return dict(version=1, time_unit='s', time_coordinates='Times are the original analysis times: not reset to zero, and no date or time zone is guessed',
                    empty_cell='No value; read the status and note of this metric. An empty cell is not 0',
                    common_identity={IDENTITY[i]: value for i, value in enumerate(self.owner.spool.identity_summary or ())
                                     if value is not None})

    def close(self):
        """关闭并删除本次索引，失败保留真实owner供重试。

        参数: 无。返回: None。异常: IO/释放错误传播，不删除输入或其他文件。
        """
        if self.closed:
            return
        if self._pending_output is not None:
            handle = self._pending_output
            try:
                _close_file_handle(handle)
            finally:
                if handle.closed:
                    self._pending_output = None
        if self._pending_reader is not None:
            self._pending_reader.close()
            self._pending_reader = None
        if self.connection is not None:
            self.connection.close()
            self.connection = None
        self.path.unlink(missing_ok=True)
        self.metrics.clear()
        _release_owned_ram(self, self._ram_cost, '_ram_cost')
        self.closed = True
