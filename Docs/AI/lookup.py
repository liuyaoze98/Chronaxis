"""查询源码或离线资料中的任务、公开接口及字段，不运行用户配置。

输入为命令行查询词及可选规范或分支。task/api/field输出JSON记录、原始指针和约束位置；
card输出一份文字任务卡（任务说明、完整示例配置和相关字段速查），outline输出某个配置主题
每个字段一行的速查，供AI一次取得写配置所需的信息，不必自行解析完整规范。dbc只读用户指定的DBC，
按关键词列出候选报文与信号（单位、换算、取值表、注释、周期），供与用户确认信号，不读取日志。
源码直接复用Current与Schema；字段查询时才在内存生成索引，不落盘、不需要
第三方库（dbc查询除外：它需要已安装chronaxis的Python，与分析运行用同一解析）。
字段命中只代表该分支存在定义，实际计划仍须用完整加载器验证。
"""
import argparse
from functools import lru_cache
import io
import json
from pathlib import Path
import re
from runpy import run_path
import sys

ROOT = Path(__file__).resolve().parent


def source_layout():
    """判断是否为源码目录。参数: 无。返回: bool。异常: 无，不为损坏的离线包补读源码。"""
    return not (ROOT / "manifest.json").is_file() and (ROOT.parent / "Current/public-api.json").is_file()


@lru_cache(maxsize=2)
def source_fields(root, language="zh"):
    """按需构造源码字段索引。参数: root为指南目录。返回: 内存文件映射。异常: 规范缺失或损坏。"""
    # 复用发行生成器，既不复制规范文件，也不把索引写进用户的源码目录。
    helper = run_path(str(root.parent.parent / "tools/ai_field_views.py"))
    files = {"schemas/" + name: (root.parent / "Schema" / name).read_bytes() for name in helper["DOCS"]}
    def encode(value):
        """编码生成器输入。参数: JSON兼容值。返回: UTF-8字节。异常: 非法JSON值。"""
        return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf8")
    if language == "en":
        translated = run_path(str(root.parent.parent / "tools/english_docs.py"))["translated_schemas"]()
        files = {"schemas/" + name: encode(value) for name, value in translated.items()}
    helper["views"](files, encode, "source")
    return files


def read(path, language="zh"):
    """参数: path为逻辑资料路径。返回: JSON数据。异常: 文件缺失或格式损坏，不静默换版本。"""
    if source_layout():
        if path == "api/index.json":
            folder = "Current/en" if language == "en" else "Current"
            public = json.loads((ROOT.parent / folder / "public-api.json").read_bytes())
            return dict(objects=[dict(name=row["name"], import_module=row.get("import_module", "chronaxis"),
                                      import_name=row.get("import_name", row["name"]), group=row["group"], signature=row["signature"],
                                      file=("../../Current/en/" if language == "en" else "../Current/") + row["target"])
                                 for row in public["objects"]])
        if path.startswith("fields/"):
            return json.loads(source_fields(ROOT, language)[path])
    return json.loads((ROOT / ("en" if language == "en" else "") / path).read_bytes())


def query(kind, term, schema=None, branch=None, language="zh"):
    """参数: kind类别、term名称/词、schema文档、branch分支。返回: 匹配条目列表。异常: 读取失败。"""
    term = term.casefold()
    if kind == "task":
        # 只查询意图、场景与相关字段，不用答案关键词误匹配别的任务。
        return [row for row in read("tasks.json", language)["tasks"] if term in
                " ".join([row["id"],row["intent"],*row.get("aliases", []),*row["fields"]]).casefold()]
    if kind == "api":
        return [row for row in read("api/index.json", language)["objects"] if term in row["name"].casefold()]
    hits = []
    # 先按主题和分支缩小范围；逐字段返回准确指针以及所在分支的检查条件。
    for card in read("fields/index.json", language)["shards"]:
        if schema and card["schema"] != schema or branch and card["branch"] != branch:
            continue
        if term not in card["names"] and not term.startswith(card["topic"].casefold()+"."):
            continue
        for row in read(card["file"], language)["fields"]:
            if term in (row["path"].casefold(),row["path"].split(".")[-1].casefold()):
                hit = dict(schema=card["schema"], branch=card["branch"], **row)
                if source_layout():
                    # 返回当前阅读位置可直接打开的规范，不暴露仅存在于ZIP内的路径。
                    prefix = "../../Schema/" if language == "en" else "../Schema/"
                    hit["source"] = hit["source"].replace("schemas/", prefix, 1)
                    hit["conditions"] = [value.replace("schemas/", prefix, 1) for value in hit["conditions"]]
                hits.append(hit)
    return hits


# 任务卡与字段速查的固定文字；配置键、类型名和机器值保持原样，只翻译说明性标签。
LABELS = {
    "zh": dict(required="必填", default="默认", values="可选", more="…共{n}项",
               note=("每行：配置位置 类型 [必填] [默认值] [可选值] — 说明。位置用点号表示嵌套，"
                     "例如rules.condition是rules列表每一项下的condition；“必填”指在所属对象或所选写法内必填；"
                     "字段之间的组合约束由run/validate检查并给出修正提示。"),
               branches="（{topic}的其他写法：{names}；需要时运行 lookup.py outline {topic} --branch <写法>）",
               choose="（{topic}有多种写法：{names}；运行 lookup.py outline {topic} --branch <写法> 查看其中一种）",
               task="任务", needs="需要的事实", applicable="适用", not_applicable="不适用",
               references="专题（适用范围仍不清楚时再读）", example="示例配置", linked="示例引用的配置",
               copy="复制到自己的工作目录后按用户的输入和要求修改；配置中的输入路径相对配置文件所在目录。",
               outline="字段速查", next="下一步",
               steps=("1. 按用户的输入和要求改写上面的配置。用户没有给出、但会改变结果的事实（文件、信号、方向、"
                      "状态码含义、边界、无效值）先问用户，不要猜，也不要读日志内容来推断；其余字段保持示例或默认。",
                      "2. python -m chronaxis validate 配置.yaml --format json，只按诊断修改；把配置和检查结果交给用户。"
                      "用户只要配置时到此结束，不运行。",
                      "3. 用户要求结果或同意运行后：python -m chronaxis run 配置.yaml --output 结果目录，运行一次。"
                      "报错时把诊断和准备做的修改告诉用户，同意后再改、再跑。",
                      "4. 按README“读结果”核对：本次结果文件见run返回的result_files；导出的原始报文在"
                      "exports_<时间>/<directory>/下，exports_<时间>.jsonl每行给出directory与files。"),
               no_card="没有任务ID {term}。可用的任务：", no_task="没有匹配“{term}”的任务。可用的任务（用 lookup.py card <任务ID> 查看）：",
               no_dbc_match="DBC中没有匹配{terms}的报文或信号；换关键词（信号名常用英文缩写，如Cur、Vol、SOC、Sta），或不加--match列出全部报文。",
               dbc_needs_chronaxis="dbc查询需要在已安装chronaxis的Python中运行（与分析运行使用同一DBC解析）。"),
    "en": dict(required="required", default="default", values="one of", more="… {n} values",
               note=("Each line: configuration position, type, [required], [default], [allowed values] — description. "
                     "Dots show nesting: rules.condition is condition inside each item of the rules list; "
                     "\"required\" means required inside its object or chosen form; "
                     "run/validate check combinations between fields and give fix hints."),
               branches="(Other forms of {topic}: {names}; run lookup.py outline {topic} --branch <form> when needed)",
               choose="({topic} has several forms: {names}; run lookup.py outline {topic} --branch <form> to see one)",
               task="Task", needs="Facts needed", applicable="Use when", not_applicable="Do not use when",
               references="Topics (read only if the scope is still unclear)", example="Example configuration",
               linked="Configuration referenced by the example",
               copy=("Copy it into your own working directory and change it for the user's inputs and request; "
                     "input paths inside a configuration are relative to the configuration file's directory."),
               outline="Field outline", next="Next steps",
               steps=("1. Rewrite the configuration above for the user's inputs and request. Ask the user about any fact that changes the result "
                      "and that the user has not given (files, signals, direction, meaning of state codes, boundaries, invalid values); do not guess "
                      "and do not infer it from log contents. Keep the other fields as in the example or at their defaults.",
                      "2. python -m chronaxis validate config.yaml --format json, and change only what the diagnostics name; give the configuration "
                      "and the check result to the user. If the user asked only for a configuration, stop here without running it.",
                      "3. After the user asks for results or agrees to run: python -m chronaxis run config.yaml --output result-folder, once. "
                      "If it fails, tell the user the diagnostics and the change you intend to make; change and run again only after the user agrees.",
                      "4. Check the results as in the README section on reading results: this run's files are listed in result_files; "
                      "exported raw frames are under exports_<time>/<directory>/, and each line of exports_<time>.jsonl gives directory and files."),
               no_card="No task ID {term}. Available tasks:", no_task="No task matches \"{term}\". Available tasks (show one with lookup.py card <task ID>):",
               no_dbc_match=("No message or signal in the DBC matches {terms}; try other keywords (signal names are often English abbreviations "
                             "such as Cur, Vol, SOC, Sta), or omit --match to list all messages."),
               dbc_needs_chronaxis="The dbc query must run in a Python where chronaxis is installed (it uses the same DBC parsing as analysis runs)."),
}
# 条件约束（allOf/if/then/else/not/依赖）只限定组合，由完整加载器检查；速查只列字段本身。
CONDITIONAL = re.compile(r"/(allOf|if|then|else|not|dependentRequired|dependentSchemas)(/|$)")
# 多分支主题在未指定分支时，若全部展开超过该字符数，只列公共字段和分支名，避免一次输出过长。
OUTLINE_LIMIT = 8000


def field_groups(topic, schema, language="zh"):
    """读取一个配置主题的字段定义。参数: topic主题、schema规范名、language语言。
    返回: {分支: 字段行列表}，同一分支的多个分片按索引顺序合并。异常: 索引或分片读取失败。"""
    groups = {}
    for card in read("fields/index.json", language)["shards"]:
        if card["topic"] == topic and card["schema"] == schema:
            groups.setdefault(card["branch"], []).extend(read(card["file"], language)["fields"])
    return groups


def value_kind(constraints):
    """推断字段类型文字。参数: constraints约束字典。返回: 如"string"或"integer|string"；无法判断时为空串。异常: 无。"""
    if "type" in constraints:
        kind = constraints["type"]
        return kind if isinstance(kind, str) else "|".join(kind)
    # 只有const/enum时按取值推断类型，布尔要先于整数判断。
    values = [constraints["const"]] if "const" in constraints else constraints.get("enum", [])
    kinds = []
    for value in values:
        name = ("null" if value is None else "boolean" if isinstance(value, bool) else "integer" if isinstance(value, int)
                else "number" if isinstance(value, float) else "string" if isinstance(value, str) else "object")
        if name not in kinds:
            kinds.append(name)
    return "|".join(kinds)


def merge_fields(rows):
    """把同一字段在不同写法下的定义合并为一条。参数: rows字段行列表。
    返回: [(位置, 信息字典)]，保持首次出现的顺序。异常: 无。"""
    order, info = [], {}
    for row in rows:
        pointer = row["source"].split("#", 1)[1] if "#" in row["source"] else row["source"]
        if CONDITIONAL.search(pointer):
            continue
        constraints = row["constraints"]
        kind = value_kind(constraints)
        if pointer.endswith("/items"):
            # 列表元素的类型并入父字段，显示为array[string]等。
            if row["path"] in info and kind:
                info[row["path"]]["items"].update(kind.split("|"))
            continue
        item = info.get(row["path"])
        if item is None:
            item = info[row["path"]] = dict(types=[], required=False, default=None, has_default=False,
                                            values=[], description="", items=set())
            order.append(row["path"])
        for part in kind.split("|") if kind else ():
            if part not in item["types"]:
                item["types"].append(part)
        # 任一写法必填即标必填；默认值取第一次出现的定义，避免不同写法的默认互相覆盖。
        item["required"] |= bool(row["required_in_parent"])
        if "default" in constraints and not item["has_default"]:
            item["default"], item["has_default"] = constraints["default"], True
        for value in ([constraints["const"]] if "const" in constraints else []) + list(constraints.get("enum", [])):
            if value not in item["values"]:
                item["values"].append(value)
        if constraints.get("description") and not item["description"]:
            item["description"] = constraints["description"]
    return [(path, info[path]) for path in order]


def field_line(path, item, language="zh"):
    """生成一行字段速查。参数: path位置、item合并后的信息、language语言。返回: 文字行。异常: 无。"""
    words = LABELS[language]
    types = [kind + ("[" + "|".join(sorted(item["items"])) + "]" if kind == "array" and item["items"] else "")
             for kind in item["types"]]
    parts = [path, "|".join(types)]
    if item["required"]:
        parts.append(words["required"])
    if item["has_default"]:
        parts.append(words["default"] + " " + json.dumps(item["default"], ensure_ascii=False))
    values = [json.dumps(value, ensure_ascii=False) for value in item["values"]]
    if values:
        # 很长的取值清单只列前10个并写明总数，完整清单仍可用field查询。
        shown = values if len(values) <= 12 else values[:10] + [words["more"].format(n=len(values))]
        parts.append(words["values"] + " " + "|".join(shown))
    description = item["description"]
    if len(values) > 1:
        # 说明取自其中一种写法，末尾“固定值”只对那一种成立；合并多个固定值后去掉，避免误导。
        description = re.sub(r"\s*(固定值：|Constant:).*$", "", description, flags=re.S)
    if description:
        parts.append("— " + description)
    return "  ".join(part for part in parts if part)


def topic_schema(topic, prefer, language="zh"):
    """选择配置主题所属的规范。参数: topic主题、prefer优先规范、language语言。
    返回: 规范名；主题不存在时为None。异常: 索引读取失败。"""
    schemas = []
    for card in read("fields/index.json", language)["shards"]:
        if card["topic"] == topic and card["schema"] not in schemas:
            schemas.append(card["schema"])
    # 同名主题可能同时出现在分析规范和公共定义规范中，按调用方偏好取，否则取分析规范。
    for name in (prefer, "analysis"):
        if name in schemas:
            return name
    return schemas[0] if schemas else None


def outline(topic, schema=None, branch=None, language="zh", used=None):
    """生成配置主题的字段速查。参数: topic主题、schema规范（省略时自动选择）、branch只看某种写法、
    language语言、used任务卡中示例实际用到的写法集合。返回: 文字；主题不存在时为空串。异常: 读取失败。"""
    words = LABELS[language]
    schema = schema or topic_schema(topic, "analysis", language)
    groups = field_groups(topic, schema, language) if schema else {}
    if branch:
        # 指定了不存在的写法时返回空串（退出码1），不退回显示公共字段冒充命中。
        if branch not in groups:
            return ""
        groups = {name: rows for name, rows in groups.items() if name in (branch, "all", "common")}
    named = [name for name in groups if name not in ("all", "common")]
    keep = set(named) if used is None else set(used) & set(named)

    def render(names):
        """按给定写法生成正文。参数: names要展开的写法集合。返回: 行列表。异常: 无。"""
        lines = []
        for name, rows in groups.items():
            if name in ("all", "common") or name in names:
                lines.append(f"[{topic}" + ("" if name in ("all", "common") else " / " + name) + "]")
                lines.extend("  " + field_line(path, item, language) for path, item in merge_fields(rows))
        return lines

    lines = render(keep)
    if used is None and not branch and len(named) > 1 and len("\n".join(lines)) > OUTLINE_LIMIT:
        # 未指定写法且全部展开过长时，只列公共字段并提示可选写法，由调用方再按需查询。
        lines = render(set()) + ["  " + words["choose"].format(topic=topic, names=", ".join(named))]
    elif used is not None and set(named) - keep:
        lines.append("  " + words["branches"].format(topic=topic, names=", ".join(sorted(set(named) - keep))))
    return "\n".join(lines)


def task_catalog(language="zh"):
    """列出全部任务ID与意图。参数: language语言。返回: 每个任务一行的文字。异常: 读取失败。"""
    return "\n".join(f"  {row['id']}: {row['intent']}" for row in read("tasks.json", language)["tasks"])


def card(task_id, language="zh"):
    """生成一份任务卡。参数: task_id精确任务ID（不区分大小写）、language语言。
    返回: 文字任务卡；没有该ID时为None。异常: 示例或索引读取失败。"""
    words = LABELS[language]
    base = ROOT / ("en" if language == "en" else "")
    row = next((row for row in read("tasks.json", language)["tasks"] if row["id"].casefold() == task_id.casefold()), None)
    if row is None:
        return None
    example = (base / row["example"]).resolve()
    text = example.read_text(encoding="utf8")
    lines = [f"# {words['task']} {row['id']}: {row['intent']}"]
    # 并非每个任务都写了全部说明字段，只列出实际存在的项。
    for key, label in (("requires", "needs"), ("applicable", "applicable"), ("not_applicable", "not_applicable")):
        if row.get(key):
            lines.append(f"{words[label]}: {row[key]}")
    if row.get("references"):
        lines.append(words["references"] + ":")
        for ref in row["references"]:
            file, _, anchor = ref["path"].partition("#")
            lines.append(f"  {(base / file).resolve()}" + ("#" + anchor if anchor else "") + f" — {ref['description']}")
    lines += ["", f"## {words['example']}: {example}", words["copy"], "", text.rstrip()]
    # 示例引用的同目录配置（批量模板、公共定义等）一并给出，最多两份，避免再逐个打开。
    linked = []
    for name in re.findall(r"^[^#\n]*?[:\[,-]\s*['\"]?([\w./-]+\.ya?ml)\b", text, flags=re.M):
        path = (example.parent / name).resolve()
        if path.is_file() and path != example and path not in linked and len(linked) < 2:
            linked.append(path)
            lines += ["", f"## {words['linked']}: {path}", "", path.read_text(encoding="utf8").rstrip()]
    # 批量示例的字段属于批量规范，其余任务优先分析规范；每个主题只展开示例实际用到的写法。
    prefer = "batch" if re.search(r"^batch_version\s*:", text, flags=re.M) else "analysis"
    lines += ["", f"## {words['outline']}", words["note"]]
    for topic in row["fields"]:
        schema = topic_schema(topic, prefer, language)
        if schema is None:
            continue
        named = [name for name in field_groups(topic, schema, language) if name not in ("all", "common")]
        used = {name for name in named if re.search(r":\s*['\"]?" + re.escape(name) + r"\b", text)}
        lines.append(outline(topic, schema, None, language, used))
    lines += ["", f"## {words['next']}", *words["steps"]]
    return "\n".join(lines)


def _display_texts(path, cantools):
    """为显示取得注释与取值表文字：按UTF-8、GBK依次严格解码DBC并另行解析一次。

    参数: path为DBC路径；cantools为已导入的模块。
    返回: {(报文ID, 信号名): (信号注释, 取值表字典)}；两种编码都不能严格解码或解析失败时返回空字典，
        调用方改用分析解析得到的文字。异常: 文件读取错误原样传播。
    分析运行按cp1252解析DBC，名称、ID和换算不受编码影响；中文注释与取值表在cp1252下是乱码，
    这里只为让用户看得懂，不改变分析使用的解析结果。
    """
    raw = Path(path).read_bytes()
    for encoding in ("utf-8", "gbk"):
        # 严格解码成功才采用该编码；UTF-8在前，避免把UTF-8文字误当GBK。
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        # 解析参数与分析运行相同；显示用解析失败时不影响查询，调用方退回分析解析的文字。
        try:
            database = cantools.database.load(io.StringIO(text), database_format="dbc", frame_id_mask=None,
                                              prune_choices=False, strict=True)
        except Exception:
            return {}
        return {(message.frame_id, signal.name): (signal.comment, signal.choices)
                for message in database.messages for signal in message.signals}
    return {}


def _scaled(signal, code):
    """把取值表原始码换算成解码值。参数: signal为cantools信号；code为原始码。
    返回: 解码值（与decode_choices=False、scaling=True的解码相同）；该版本cantools没有换算接口时为None。异常: 无。"""
    try:
        return signal.conversion.raw_to_scaled(code, decode_choices=False)
    except (AttributeError, TypeError, ValueError):
        return None


def _auto_invalid(signal):
    """列出分析运行按取值表自动排除的码（与程序同一识别函数，FIX-INVALID-01）。

    参数: signal为分析解析得到的cantools信号。返回: [{raw:[起,止], label:文字, value:[解码下界,上界]}]；
        取值表没有表示无效的文字时为空列表；IEEE浮点信号或当前chronaxis没有该识别函数时为None。异常: 无。
    """
    try:
        from chronaxis.planning.dbc_defaults import _decoded_interval, _invalid_raw_ranges
    except ImportError:
        return None
    if signal.is_float:
        return None
    return [dict(raw=[first, last], label=label, value=list(_decoded_interval(signal, first, last)))
            for first, last, label in _invalid_raw_ranges(signal)]


def dbc_signals(path, matches=(), language="zh"):
    """按关键词列出DBC中的报文与信号，供与用户确认用哪些信号；只读DBC，不读日志。

    参数:
        path (str): 用户指定的DBC路径。
        matches (list[str]): 关键词，不区分大小写；匹配信号名、报文名、单位、注释和取值表文字，任一命中即列出。
            为空时只列每个报文的ID、名称、周期和信号名。
        language (str): 保留参数，输出字段名不随语言变化。
    返回: list[dict]。有关键词时每个命中信号一条：frame_id（十六进制）、extended、message、cycle_time_ms、is_fd、
        signal、unit、scale、offset、minimum、maximum、comment，以及choices：取值表每项一条{raw原始码、value解码值、
        label文字}，没有取值表为null。value与分析运行解码得到的值相同。auto_invalid列出分析运行默认自动排除的码
        （见_auto_invalid）；取值表没有标出、但数据规范规定的无效码，把raw写进invalid_raw_codes。
    异常: ModuleNotFoundError表示当前Python未安装chronaxis或cantools；DBC打开或解析错误原样传播。
    名称、ID、换算与分析运行一致（同一加载函数）；注释与取值表文字见_display_texts。
    """
    import cantools
    from chronaxis.dbc_loading import load_dbc_file
    database = load_dbc_file(path, cantools)
    texts = _display_texts(path, cantools)
    terms = [term.casefold() for term in matches if term]
    rows = []
    for message in database.messages:
        head = dict(frame_id=f"0x{message.frame_id:X}", extended=bool(message.is_extended_frame), message=message.name,
                    cycle_time_ms=message.cycle_time, is_fd=bool(message.is_fd))
        # 没有关键词时只给报文概览，避免一次输出整份DBC的全部信号细节。
        if not terms:
            rows.append(dict(head, signals=[signal.name for signal in message.signals]))
            continue
        for signal in message.signals:
            comment, choices = texts.get((message.frame_id, signal.name), (signal.comment, signal.choices))
            # 取值表的键是原始码（写invalid_raw_codes用它）；按信号自身的换算求出分析运行解码后的值，写invalid_values时须用这个值。
            labels = [dict(raw=int(code), value=_scaled(signal, code), label=str(label))
                      for code, label in (choices or {}).items()] or None
            haystack = " ".join([signal.name, message.name, signal.unit or "", comment or "",
                                 *(item["label"] for item in labels or ())]).casefold()
            # 任一关键词出现在名称、单位、注释或取值文字中即列出；不按日志数据筛选或排序。
            if any(term in haystack for term in terms):
                rows.append(dict(head, signal=signal.name, unit=signal.unit, scale=signal.scale, offset=signal.offset,
                                 minimum=signal.minimum, maximum=signal.maximum, choices=labels, comment=comment,
                                 auto_invalid=_auto_invalid(signal)))
    return rows


if __name__ == "__main__":
    # 区分“没有匹配项”和成功命中，绝不自动改名或选第一个歧义项。
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("task","api","field","card","outline","dbc"))
    parser.add_argument("term")
    parser.add_argument("--match", action="append", default=[])
    parser.add_argument("--schema")
    parser.add_argument("--branch")
    parser.add_argument("--language", choices=("zh", "en"), default="zh")
    args = parser.parse_args()
    if args.kind == "card":
        # 任务卡只接受精确ID；没有时在stderr列出全部任务，退出码1，不猜测用户要哪一个。
        result = card(args.term, args.language)
        if result is None:
            print(LABELS[args.language]["no_card"].format(term=args.term) + "\n" + task_catalog(args.language), file=sys.stderr)
            raise SystemExit(1)
        print(result)
        raise SystemExit(0)
    if args.kind == "dbc":
        # DBC查询只读用户指定的DBC；没有chronaxis时退出码2，没有命中时stdout为[]、退出码1，提示写到stderr。
        try:
            rows = dbc_signals(args.term, args.match, args.language)
        except ModuleNotFoundError:
            print(LABELS[args.language]["dbc_needs_chronaxis"], file=sys.stderr)
            raise SystemExit(2)
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        if not rows:
            print(LABELS[args.language]["no_dbc_match"].format(terms="、".join(args.match)), file=sys.stderr)
        raise SystemExit(0 if rows else 1)
    if args.kind == "outline":
        result = outline(args.term, args.schema, args.branch, args.language)
        if result:
            print(LABELS[args.language]["note"] + "\n" + result)
        raise SystemExit(0 if result else 1)
    matches = query(args.kind, args.term, args.schema, args.branch, args.language)
    print(json.dumps(matches, ensure_ascii=False, indent=2))
    if args.kind == "task" and not matches:
        # stdout仍是空JSON列表，便于程序判断；提示和任务清单写到stderr，供阅读者直接选ID。
        print(LABELS[args.language]["no_task"].format(term=args.term) + "\n" + task_catalog(args.language), file=sys.stderr)
    raise SystemExit(0 if matches else 1)
