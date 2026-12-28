"""一次收集独立配置错误，并阻断依赖坏声明的检查。

输入是已解析配置，输出为定位诊断或完整计划。Schema只负责结构与单字段约束；
语义仍由原解析器检查。只跳过无效声明，不改配置、不补假值，不创建可运行残缺计划。
上下文仅覆盖本次同步构建，退出后恢复；schema来自唯一维护的Docs/Schema，安装时随包提供。
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache, wraps
from pathlib import Path
import json

from jsonschema import Draft202012Validator, validators
from ..configuration.models import field_path_text
from .checks import PlanValidationError


_ACTIVE = ContextVar('chronaxis_configuration_diagnostics', default=None)


@lru_cache(maxsize=4)
def schema_validator(name):
    """加载只读结构规范。参数: 固定规范名。返回: validator。异常: 安装缺资源或规范损坏。

    原生整数检查与typed API一致，不让bool或1.0冒充整数；不访问网络引用。
    """
    package = Path(__file__).resolve().parents[1]
    path = package / 'schemas' / name
    if not path.is_file():
        path = package.parents[1] / 'Docs' / 'Schema' / name
    schema = json.loads(path.read_text(encoding='utf-8-sig'))
    checker = Draft202012Validator.TYPE_CHECKER.redefine('integer',
        lambda checker, value: type(value) is int)
    return validators.extend(Draft202012Validator, type_checker=checker)(schema)


def _host_validator(validator, extensions):
    """在本次验证器中放行宿主已登记的操作名。参数: 原规范、注册。返回: 独立验证器。异常: 注册非法。

    只复制变化的字典路径；内置操作和无注册的 CLI 始终使用原规范，不改变共享缓存。
    """
    schema = validator.schema
    sections = dict(schema['properties'])
    for section, names in (('calculations', extensions.reductions), ('transforms', extensions.transforms)):
        if not names:
            continue
        array = sections[section]
        item = array['items']
        operations = item['properties']['operation']
        properties = dict(item['properties'], operation=dict(operations, enum=[*operations['enum'], *names]))
        sections[section] = dict(array, items=dict(item, properties=properties))
    return type(validator)(dict(schema, properties=sections))


def _specific_errors(error):
    """展开最适用联合分支，避免列出不相关格式的全部缺项。

    参数: jsonschema错误。返回: 叶错误迭代器。异常: 无。
    优先匹配已有字段的const/enum判别，再选择错误最少的分支；未知判别值保留父错误。
    """
    if error.validator not in ('oneOf', 'anyOf') or not error.context:
        yield error
        return
    groups = {}
    for child in error.context:
        groups.setdefault(child.schema_path[0], []).append(child)
    instance = error.instance
    # 各分支里同名字段的可选值：只有可选值在分支之间不同的字段才能用来区分分支（如source_type）；
    # 各分支可选值都相同的字段（如file_merge）写错时不能据此改选别的分支、报出无关缺项（VOLUME-JOIN-01）。
    choices = {}
    for branch in error.validator_value:
        for key, rule in branch.get('properties', {}).items() if type(branch) is dict else ():
            # 同一字段在有的分支写const、有的写enum（如source_type），两种都算作该分支的可选值。
            if type(rule) is dict and ('enum' in rule or 'const' in rule):
                values = rule['enum'] if 'enum' in rule else [rule['const']]
                choices.setdefault(key, set()).add(tuple(map(repr, values)))
    candidates = []
    for index, children in groups.items():
        branch = error.validator_value[index]
        score = 0
        if 'type' in branch:
            # 先按输入真实类型选分支，不能把坏对象误诊为“应填写字符串”。
            types = branch['type'] if type(branch['type']) is list else [branch['type']]
            matching = any(Draft202012Validator.TYPE_CHECKER.is_type(instance, name) for name in types)
            score += 1000 if matching else -1000
        for key, rule in branch.get('properties', {}).items():
            if type(instance) is dict and key in instance:
                if 'const' in rule:
                    score += 10 if instance[key] == rule['const'] else -100
                elif 'enum' in rule:
                    if instance[key] in rule['enum']:
                        score += 5
                    elif len(choices.get(key, ())) > 1:
                        score -= 100
        candidates.append((score, -len(children), index, children))
    chosen = max(candidates, key=lambda item: item[:3])[-1]
    for child in chosen:
        yield from _specific_errors(child)


_EDITS = '$.outputs.can_frames.edits'  # 改写在配置里的位置，见DiagnosticCollection.edit_issues。


class DiagnosticCollection:
    """持有本次有限错误、阻断说明和无效对象；不保存输入或运行结果。"""

    def __init__(self, config, schema_name='analysis.schema.json', *, extensions=None):
        """检查所有独立结构字段。参数: 原配置和规范名。返回: 新集合。异常: 资源错误。"""
        self.errors = []
        self.blocked = []
        self.invalid_names = set()
        self.invalid_nodes = set()
        self.invalid_sources = set()
        self.checking_derived = False
        self.edit_issues = []
        validator = schema_validator(schema_name)
        if extensions is not None:
            from ..extensions import ExtensionRegistry
            if type(extensions) is not ExtensionRegistry or type(config) is not dict or config.get('config_version') != 4:
                raise PlanValidationError('$.config_version','host extensions need version 4 and an ExtensionRegistry')
            validator = _host_validator(validator, extensions)
        for error in validator.iter_errors(config):
            for issue in _specific_errors(error):
                path = tuple(issue.absolute_path)
                code = 'invalid_config'
                # 未专门处理的Schema约束也使用项目文案，不透传校验器内部英文。
                message = 'the value or field combination does not fit this config'
                hint = 'fix the value as the field reference describes'
                if issue.validator == 'required':
                    missing = sorted(key for key in issue.validator_value if key not in issue.instance)
                    for key in missing:
                        # 报文导出的文件名没有默认值（FRAME-CONVERT-01）：修正说明给出写法，不只说“补充name”。
                        if (*path, key) == ('outputs', 'can_frames', 'name'):
                            from ..results.frame_names import HINT
                            hint = 'write an output frame file name without extension, for example name: charge_session; ' + HINT
                        else:
                            hint = 'add this to the object: ' + key
                        self.add(PlanValidationError(field_path_text((*path, key)),
                            'missing required field: ' + key, 'invalid_config' if 'field' in path else 'missing_field', hint=hint))
                    continue
                if issue.validator == 'additionalProperties' and type(issue.instance) is dict:
                    from difflib import get_close_matches
                    unknown = set(issue.instance) - set(issue.schema.get('properties', {}))
                    for key in sorted(unknown):
                        candidate = get_close_matches(key, list(issue.schema.get('properties', {})), n=1, cutoff=0.65)
                        if key in ('workers', 'max_workers') and 'process_count' in issue.schema.get('properties', {}):
                            candidate = ['process_count']
                        if key == 'cache_policy' and path and path[0] == 'message_calculations':
                            self.add(PlanValidationError(field_path_text((*path, key)),
                                'the old cache policy is not wired yet; only current_message-v1 is supported', 'capability_unavailable'))
                        elif key == 'ranges' and path[:3] == ('outputs', 'can_frames', 'edits'):
                            # 分析配置里的改写用when限定时间（CAN-TOOLS-03/C2）：ranges只在转换配置里有，说明该怎样写。
                            self.add(PlanValidationError(field_path_text((*path, key)), 'an analysis config limits edits with when, not ranges',
                                'unknown_field', hint='write a rule with a time condition, for example condition: time >= "2026-07-03 15:59:10", '
                                'and when: {rule: its name}; or limit the analysis with dataset.domain'))
                        else:
                            known_in_other_mode = path and path[-1] == 'time' and key in ('clock', 'timezone')
                            self.add(PlanValidationError(field_path_text((*path, key)),
                                ('field not used in this time mode: ' if known_in_other_mode else 'unknown field: ') + key,
                                'invalid_config' if 'field' in path or known_in_other_mode else 'unknown_field',
                                hint=('did you mean ' + candidate[0] + '?' if candidate else 'check the spelling, or delete a field that does not apply')))
                    continue
                if issue.validator == 'type':
                    type_names = {'object': 'object', 'array': 'list', 'string': 'text',
                                  'integer': 'integer', 'number': 'number', 'boolean': 'true/false', 'null': 'null'}
                    expected = issue.validator_value if type(issue.validator_value) is list else [issue.validator_value]
                    code, message = 'invalid_type', 'the value must be ' + ' or '.join(type_names.get(value, 'the required type') for value in expected)
                    if path == ('outputs', 'html_report'):
                        message += ', or an object with curves, extra_signals, pre and post'
                    if path[-2:] == ('conversion', 'input_unit') and issue.instance is None:
                        message = 'input_unit cannot be null; leave the field out to find the input unit automatically'
                        hint = 'delete input_unit, or write a non-empty unit string to set it'
                elif issue.validator in ('enum', 'const'):
                    code = 'invalid_choice'
                    message = 'the value must be one of ' + str(issue.validator_value)
                    values = issue.validator_value if issue.validator == 'enum' else [issue.validator_value]
                    if len(values) == 1 and path:
                        label = '.'.join(str(part) for part in path[-2:]) if path[-1] == 'mode' else str(path[-1])
                        message = label + ' must be ' + str(values[0])
                    if path and path[-1] == 'source_type':
                        code = 'capability_unavailable'
                    if path and path[-1] == 'file_merge' and type(issue.instance) is str:
                        # 旧取值改名或删去时给出新名字（VOLUME-JOIN-01，英文）。
                        from ..sources.file_merge_auto import spec_file_merge
                        try:
                            spec_file_merge(issue.instance)
                        except ValueError as error:
                            message = str(error)
                elif issue.validator in ('minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum'):
                    code = 'out_of_range'
                    relation = {'minimum': 'at least ', 'maximum': 'at most ',
                                'exclusiveMinimum': 'more than ', 'exclusiveMaximum': 'less than '}[issue.validator]
                    message = 'the value must be ' + relation + str(issue.validator_value)
                    if path[-2:] == ('bits', 'byte_count'):
                        # 超过8个字节的位置只能改写或解码导出，分析里的信号必须是数（CAN-TOOLS-04/B3）：说明原因与去处。
                        from ..sources.bit_fields import too_long_for_number
                        problem = too_long_for_number(issue.instance)
                        if problem is not None:
                            message, hint = str(problem), problem.hint
                elif issue.validator in ('minLength', 'maxLength', 'minItems', 'maxItems'):
                    subject = 'the text length must be ' if issue.validator.endswith('Length') else 'the number of list items must be '
                    relation = 'at least ' if issue.validator.startswith('min') else 'at most '
                    message = subject + relation + str(issue.validator_value)
                elif issue.validator == 'uniqueItems' and path == ('outputs', 'html_report', 'extra_signals'):
                    # 位置指到重复的那一项，写明是哪个名字；重复几处就报几处。
                    for index, name in enumerate(issue.instance):
                        if name in issue.instance[:index]:
                            self.add(PlanValidationError(field_path_text((*path, index)), f'{name} is listed more than once', code, hint='list each signal once'))
                    continue
                elif issue.validator == 'not':
                    forbidden = issue.validator_value.get('required', ()) if type(issue.validator_value) is dict else ()
                    if type(issue.instance) is dict and len(forbidden) == 1:
                        path = (*path, forbidden[0])
                        message = 'this field cannot be used with this operation or config: ' + str(forbidden[0])
                    elif type(issue.instance) is dict and forbidden:
                        message = 'these fields cannot be used together: ' + ', '.join(forbidden)
                    elif issue.validator_value == {} and path:
                        message = 'this field cannot be used with this operation or config: ' + str(path[-1])
                    else:
                        message = 'this value or field combination does not apply to this config'
                    hint = 'delete the fields that do not apply, or follow the field notes of the chosen operation'
                elif issue.validator == 'pattern':
                    message = 'the text does not have the required format: ' + str(issue.validator_value)
                    if path and (path[-1].endswith('duration') or path[-1] in ('valid_for','period','pre','post','min_delay','max_delay')):
                        code = 'invalid_duration'
                if path and path[-1] == 'config_version':
                    code = 'invalid_choice'
                if path and path[-1] == 'anchor':
                    code = 'invalid_config'
                # 原定位模型使用统一invalid_config；保留机器码，位置细化到真实坏字段。
                if code not in ('unknown_field', 'missing_field') and (
                    'field' in path or 'update_message' in path or 'dbc_by_channel' in path or
                    (path and path[0] == 'message_calculations' and 'parameters' in path)):
                    code = 'invalid_config'
                if path and path[-1] == 'channel':
                    message = 'a channel must be an integer starting from 1'
                self.add(PlanValidationError(field_path_text(path), message, code, hint=hint))
        # 改写（outputs.can_frames.edits）的写法由results.frame_edit.read_edits核对，与转换配置同一套说明与改法；规范查出的先留着，
        # 那里没有报错时才报（见finish），免得只给出规范的笼统文字（CAN-TOOLS-04/D1）。
        self.edit_issues = [item for item in self.errors if item.path.startswith(_EDITS)]
        self.errors = [item for item in self.errors if not item.path.startswith(_EDITS)]

    def add(self, error):
        """登记唯一错误。参数: PlanValidationError。返回: None。异常: 无。"""
        if not any(item.path == error.path and item.code == error.code for item in self.errors):
            self.errors.append(error)

    def usable(self, path):
        """判断对象是否有结构错误。参数: JSON路径。返回: bool。异常: 无。"""
        return not any(item.path == path or item.path.startswith(path + '.') or
                       item.path.startswith(path + '[') for item in self.errors)

    def block(self, path, reason):
        """记录依赖阻断，避免派生假错误。参数: 字段路径/原因。返回: None。异常: 无。"""
        record = dict(path=path, reason=reason)
        if record not in self.blocked:
            self.blocked.append(record)

    @contextmanager
    def stage(self, path, *, requires=True, check=True):
        """隔离一个有明确依赖的检查。参数: 路径/依赖是否有效。返回: 是否执行。异常: 非配置错误传播。"""
        if check and not self.usable(path):
            yield False
            return
        if not requires:
            self.block(path, 'a setting this depends on is invalid; fix that first and check again')
            yield False
            return
        try:
            yield True
        except PlanValidationError as error:
            if error.code == 'blocked_dependency':
                self.block(error.path, error.message)
            else:
                self.add(error)

    def finish(self):
        """有错则统一抛出，不返回残缺计划。参数: 无。返回: None。异常: PlanValidationError。"""
        if self.edit_issues and not any(item.path.startswith(_EDITS) for item in self.errors):
            for item in self.edit_issues:
                self.add(item)
        if self.errors:
            # 拼写建议先于其缺项；操作名决定后续填写规则，先于其他独立字段错误。
            def priority(error):
                """参数: 单条诊断。返回: 根因优先级。异常: 无。"""
                if error.code == 'unknown_field':
                    return 0
                if error.path.endswith('.operation') and error.code in ('missing_field', 'invalid_choice', 'invalid_type'):
                    return 1
                return 3 if error.code == 'missing_field' else 2
            self.errors.sort(key=priority)
            raise PlanValidationError.from_diagnostics(self.errors, self.blocked)


def current_collection():
    """返回当前构建的集合。参数: 无。返回: 集合或None。异常: 无。"""
    return _ACTIVE.get()


@contextmanager
def collecting(collection):
    """临时接入本次构建。参数: 集合。返回: 无。异常: 原异常传播，始终恢复上下文。"""
    token = _ACTIVE.set(collection)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def usable_node(path, raw=None):
    """跳过坏节点且记录名称供依赖判断。参数: 路径/原声明。返回: bool。异常: 无。"""
    active = current_collection()
    if active is None:
        return True
    if active.usable(path):
        # 引用坏规则或窗口时，只说明未检查，不再伪报该名称不存在。
        if type(raw) is dict:
            for key in ('expr', 'condition'):
                try:
                    require_expression_dependencies(raw.get(key), path + '.' + key, ())
                except PlanValidationError as error:
                    active.block(error.path, error.message)
                    if type(raw.get('name')) is str:
                        active.invalid_nodes.add(raw['name'])
                    return False
            references = [raw.get(key) for key in ('rule', 'window', 'start', 'response')]
            scope = raw.get('scope')
            if type(scope) is str and ':' in scope:
                references.append(scope.split(':', 1)[1])
            if any(type(name) is str and name in active.invalid_nodes for name in references):
                active.block(path, 'the referenced rule or window is invalid')
            else:
                return True
        else:
            return True
    _mark_invalid(active, path, raw)
    return False


def _mark_invalid(active: 'DiagnosticCollection', path: str, raw: object) -> None:
    """记下坏节点的名称，供依赖判断阻断而不是再报“未知别名”。

    参数: active (DiagnosticCollection): 当前集合；path (str): 节点路径；raw (object): 节点原声明。
    返回: None。异常: 无。来源记在invalid_sources，信号与派生记在invalid_names，其余有名称的节点记在invalid_nodes。
    """
    if path.startswith('$.sources['):
        import re
        index = re.match(r'\$\.sources\[(\d+)\]', path)
        name = raw.get('name') if type(raw) is dict else None
        active.invalid_sources.add(name if type(name) is str else 'source_' + str(int(index[1]) + 1))
    elif type(raw) is dict and type(raw.get('name')) is str:
        names = active.invalid_names if path.startswith(('$.signals[', '$.derived.')) else active.invalid_nodes
        names.add(raw['name'])


def collect_node_error(error, path, raw):
    """收集单节点失败；非汇总模式保持原抛出行为。参数: 异常/路径/声明。返回: None。异常: 原错误。"""
    active = current_collection()
    if active is None:
        raise error
    if error.code == 'blocked_dependency':
        active.block(error.path, error.message)
        if type(raw) is dict and type(raw.get('name')) is str:
            names = active.invalid_names if path.startswith(('$.signals[', '$.derived.')) else active.invalid_nodes
            names.add(raw['name'])
        return
    active.add(error)
    # 错误报在节点之外（例如信号要按DBC解码而来源没写dbc_by_channel，报在来源位置，FRAME-CONVERT-01）时，
    # 节点同样不可用：直接记下名称；报在节点之内的照旧由usable_node判断并记下。
    if not (error.path == path or error.path.startswith(path + '.') or error.path.startswith(path + '[')):
        _mark_invalid(active, path, raw)
        return
    usable_node(path, raw)


def require_expression_dependencies(text, path, derived):
    """遇到已知坏信号只阻断当前表达式。参数: 文本/位置/派生定义。返回: None。异常: 依赖阻断。

    只读取AST名称，不执行表达式；真正的语法、dtype和单位仍由表达式编译器检查。
    """
    import ast
    active = current_collection()
    if active is None or not active.invalid_names or type(text) is not str:
        return
    definitions = {item.name: item.expr for item in derived}
    visited = set()
    pending = [text]
    while pending:
        value = pending.pop()
        try:
            names = {node.id for node in ast.walk(ast.parse(value, mode='eval')) if isinstance(node, ast.Name)}
        except SyntaxError:
            return
        bad = names & active.invalid_names
        if bad:
            raise PlanValidationError(path, 'a signal or derived item this depends on is invalid: ' + ', '.join(sorted(bad)), 'blocked_dependency')
        for name in names - visited:
            visited.add(name)
            if name in definitions:
                pending.append(definitions[name])


def expression_scope(text, bindings, derived):
    """给单项静态诊断选择真实依赖，避免无关坏派生项遮蔽此项。

    参数: 表达式/声明绑定/全部派生。返回: 仅用于静态诊断的绑定和派生。异常: 原模型错误。
    全计划仍逐项检查所有派生；此处不创建运行计划或修改输入配置。
    """
    active = current_collection()
    if active is None or (not active.checking_derived and not active.errors):
        return bindings, derived
    import ast
    from dataclasses import replace
    definitions = {item.name: item for item in derived}
    selected = set()
    pending = [text]
    while pending:
        value = pending.pop()
        if type(value) is not str:
            continue
        try:
            names = {node.id for node in ast.walk(ast.parse(value, mode='eval')) if isinstance(node, ast.Name)}
        except SyntaxError:
            continue
        for name in names & definitions.keys() - selected:
            selected.add(name)
            pending.append(definitions[name].expr)
    required = tuple(item for item in derived if item.name in selected)
    return replace(bindings, derived_names=tuple(item.name for item in required)), required


def diagnose_plan(function):
    """为计划入口建立唯一诊断上下文。参数: 构建方法。返回: 包装方法。异常: 完整配置错误。

    合法输入只构建一次；错误输入从不返回局部计划，且始终恢复上层上下文。
    """
    @wraps(function)
    def checked(cls, config, *args, **kwargs):
        """调用一次构建。参数: 原配置及路径参数。返回: 完整计划。异常: 汇总配置错误。"""
        from .checks import require_json_value
        require_json_value(config, '$')
        collection = DiagnosticCollection(config, extensions=kwargs.get('extensions'))
        with collecting(collection):
            try:
                result = function(cls, config, *args, **kwargs)
            except PlanValidationError as error:
                if tuple(collection.errors) == error.diagnostics:
                    raise
                for item in error.diagnostics:
                    collection.add(item)
                collection.finish()
            collection.finish()
            return result
    return checked
