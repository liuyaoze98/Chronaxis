"""核对源码AI指南可直接阅读、查询，并与独立ZIP保持相同任务和字段含义。

只读取公开文档和合成资料，在临时目录解压生成包；不导入分析库、不读取业务日志。
验证实际路径和规范指针，避免仅用存在一个README证明源码入口已修复。
"""
import json
from pathlib import Path
import re
from runpy import run_path
import tempfile
import unittest
from zipfile import ZipFile
from io import BytesIO


ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "Docs/AI"


class AISourceEntryTests(unittest.TestCase):
    """源码与打包指南共享语义，各自返回所在目录可用的文件路径。"""

    @classmethod
    def setUpClass(cls):
        """准备临时资料包。参数: 无。返回: None。异常: 构建或文件缺失错误。"""
        cls.temp = tempfile.TemporaryDirectory(prefix="chronaxis-source-guide-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bundle = Path(cls.temp.name)
        build = run_path(str(ROOT / "tools/build_ai_guide.py"))["build"]
        # 工作区保留用户冲突副本；此测试只核资料结构，正式发行另从干净树核运行摘要。
        with ZipFile(BytesIO(build(verify_runtime=False))) as archive:
            archive.extractall(cls.bundle)
        cls.source_query = staticmethod(run_path(str(GUIDE / "lookup.py"))["query"])
        cls.bundle_query = staticmethod(run_path(str(cls.bundle / "lookup.py"))["query"])

    def test_source_markdown_links_and_task_paths_exist(self):
        """从源码直接打开导航与示例。参数: 无。返回: None。异常: 悬空引用时报错。"""
        for path in GUIDE.glob("*.md"):
            body = path.read_text(encoding="utf8").split("## 变更履历")[0].split("## 版本记录")[0]
            for link in re.findall(r"\[[^\]\n]*\]\(([^\s)]+)\)", body):
                target = link.split("#", 1)[0]
                if target and not target.startswith(("https://", "http://")):
                    self.assertTrue((path.parent / target).is_file(), (path, link))
        for directory in (GUIDE, GUIDE / "en"):
            tasks = json.loads((directory / "tasks.json").read_bytes())["tasks"]
            for row in tasks:
                path = (directory / row["example"]).resolve()
                self.assertTrue(path.is_relative_to(ROOT / "Docs/Current/examples"), row)
                self.assertTrue(path.is_file(), row)
                self.assertIn(row["example"], row["verify"])

    def test_task_and_api_queries_return_current_layout_paths(self):
        """核对查询命中内容和可打开路径。参数: 无。返回: None。异常: 路径或任务不一致。"""
        for query, folder in ((self.source_query, GUIDE), (self.bundle_query, self.bundle)):
            tasks = query("task", "持续")
            self.assertTrue(any(row["id"] == "CONDITION_ENERGY" for row in tasks))
            for row in tasks:
                self.assertTrue((folder / row["example"]).is_file())
            for row in query("api", "AnalysisRunner"):
                file, _, anchor = row["file"].partition("#")
                self.assertTrue((folder / file).is_file())
                if anchor:
                    self.assertIn('id="' + anchor + '"', (folder / file).read_text(encoding="utf8"))
        self.assertEqual([row["name"] for row in self.source_query("api", "AnalysisRunner")],
                         [row["name"] for row in self.bundle_query("api", "AnalysisRunner")])

    def test_field_queries_agree_and_resolve_source_schema_pointers(self):
        """反查规范而非仅比较字段名。参数: 无。返回: None。异常: 错指针或约束差异。"""
        for term, branch in (("valid_for", None), ("source_type", "can_asc")):
            source = self.source_query("field", term, "analysis", branch)
            bundle = self.bundle_query("field", term, "analysis", branch)
            self.assertTrue(source)
            normalized = json.loads(json.dumps(source).replace("../Schema/", "schemas/"))
            self.assertEqual(normalized, bundle)
            for row in source:
                file, pointer = row["source"].split("#", 1)
                node = json.loads((GUIDE / file).read_bytes())
                for part in pointer.split("/")[1:]:
                    key = part.replace("~1", "/").replace("~0", "~")
                    node = node[int(key)] if isinstance(node, list) else node[key]
                for name, expected in row["constraints"].items():
                    self.assertEqual(node[name], expected)

    def test_enum_code_constraint_indexes_direct_and_grouped_signals(self):
        """按分析规范本身检索原码触发条件。参数：无。返回：无。异常：遗漏路径或错误标注触发字段。"""
        dependency = "/dependentSchemas/code_dtype"
        for language in ("zh", "en"):
            hits = self.bundle_query("field", "dtype", "analysis", "conditions", language)
            selected = [row for row in hits if row["source"].endswith(dependency + "/properties/dtype")]
            self.assertCountEqual([row["path"] for row in selected], ["signals.dtype", "signals.signals.dtype"])
            for row in selected:
                self.assertEqual(row["constraints"]["const"], "enum")
                self.assertIn(row["source"].rsplit("/properties/", 1)[0], row["conditions"])

    def test_bundle_has_no_source_directory_dependency(self):
        """完整独立ZIP不留下仓库路径。参数: 无。返回: None。异常: 逃逸或缺文件。"""
        for name in ("README.md", "workflow.md", "semantics.md", "tasks.json"):
            body = (self.bundle / name).read_text(encoding="utf8")
            self.assertNotIn("../Current/", body)
            self.assertNotIn("../Schema/", body)
        check = run_path(str(ROOT / "tests/ai_release/check_bundle.py"))["check"]
        archive = self.bundle.parent / (self.bundle.name + ".zip")
        self.addCleanup(archive.unlink, missing_ok=True)
        with ZipFile(archive, "w") as stream:
            for path in self.bundle.rglob("*"):
                if path.is_file():
                    stream.write(path, path.relative_to(self.bundle).as_posix())
        published = check(archive)
        source_ids = [item["id"] for item in json.loads((GUIDE / "tasks.json").read_bytes())["tasks"]]
        self.assertTrue({"HOST_EXTENSION", "TEMPORAL_CURRENT", "POWER_STATISTICS", "CALIBRATION"} <= set(source_ids))
        for tasks in (self.bundle / "tasks.json", self.bundle / "en/tasks.json"):
            self.assertEqual([item["id"] for item in json.loads(tasks.read_bytes())["tasks"]], source_ids)
        self.assertEqual((published["tasks"], published["english_tasks"]), (len(source_ids), len(source_ids)))

    def test_card_gives_full_example_and_used_branch_outline_in_both_layouts(self):
        """任务卡一次给出完整示例与所用写法的字段速查。参数：无。返回：无。异常：示例缺失、写法缺失或两种布局不一致。"""
        for folder in (GUIDE, self.bundle):
            tools = run_path(str(folder / "lookup.py"))
            for language in ("zh", "en"):
                base = folder / ("en" if language == "en" else "")
                row = next(item for item in json.loads((base / "tasks.json").read_bytes())["tasks"] if item["id"] == "CONDITION_ENERGY")
                text = tools["card"]("condition_energy", language)
                # 任务ID不区分大小写；示例全文原样出现，路径给出可直接打开的绝对位置。
                example = (base / row["example"]).resolve()
                self.assertIn(example.read_text(encoding="utf8").rstrip(), text)
                self.assertIn(str(example), text)
                # 示例写了rule_type: condition_duration，只展开这种写法，其他写法列名供再查。
                self.assertIn("[rules / condition_duration]", text)
                self.assertNotIn("[rules / hysteresis]", text)
                self.assertIn("hysteresis", text)
                for topic in row["fields"]:
                    self.assertIn("[" + topic, text)
        # 字段速查只依赖规范内容，源码目录与离线包逐字一致。
        source, bundle = run_path(str(GUIDE / "lookup.py")), run_path(str(self.bundle / "lookup.py"))
        for language in ("zh", "en"):
            for topic, branch in (("windows", None), ("rules", "condition_duration"), ("sources", "can_asc")):
                self.assertEqual(source["outline"](topic, None, branch, language), bundle["outline"](topic, None, branch, language))

    def test_card_inlines_referenced_configuration_and_uses_batch_schema(self):
        """示例引用的配置一并给出，批量示例按批量规范列字段。参数：无。返回：无。异常：引用配置或批量字段缺失。"""
        tools = run_path(str(self.bundle / "lookup.py"))
        imports = tools["card"]("IMPORT")
        self.assertIn((self.bundle / "examples/shared/definitions.yaml").read_text(encoding="utf8").rstrip(), imports)
        batch = tools["card"]("FAST_TEMPLATE_TOTAL")
        self.assertIn((self.bundle / "examples/fast/batch-analysis.yaml").read_text(encoding="utf8").rstrip(), batch)
        for topic in ("[template]", "[inputs]", "[process_count]"):
            self.assertIn(topic, batch)

    def test_outline_merges_forms_and_skips_conditional_rows(self):
        """同一字段的多种写法合并为一行，条件约束不单列。参数：无。返回：无。异常：重复行或取值遗漏。"""
        tools = run_path(str(self.bundle / "lookup.py"))
        text = tools["outline"]("windows")
        lines = [line.strip() for line in text.splitlines() if line.startswith("  ")]
        paths = [line.split("  ", 1)[0] for line in lines]
        self.assertEqual(len(paths), len(set(paths)), paths)
        mode = next(line for line in lines if line.startswith("windows.interval.mode "))
        self.assertIn('"actual"|"fixed"|"dbc"', mode)
        # 合并后的说明不能保留只对其中一种写法成立的“固定值”。
        self.assertNotIn("固定值", mode)
        self.assertEqual(tools["outline"]("sources", None, "no_such_form"), "")
        self.assertIsNone(tools["card"]("NO_SUCH_TASK"))

    def test_cli_task_miss_keeps_json_and_lists_tasks_on_stderr(self):
        """无匹配时stdout仍为空JSON列表、退出码1，stderr列出全部任务。参数：无。返回：无。异常：输出格式或退出码改变。"""
        import subprocess
        import sys
        ids = [row["id"] for row in json.loads((self.bundle / "tasks.json").read_bytes())["tasks"]]
        # 以隔离模式运行离线包内的查询脚本，与AI在安装目录中的调用方式相同。
        run = subprocess.run([sys.executable, "-X", "utf8", "-I", str(self.bundle / "lookup.py"), "task", "不存在的关键词"],
                             capture_output=True, encoding="utf8")
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout), [])
        for task_id in ids:
            self.assertIn(task_id, run.stderr)
        card = subprocess.run([sys.executable, "-X", "utf8", "-I", str(self.bundle / "lookup.py"), "card", "EXPORT"],
                              capture_output=True, encoding="utf8")
        self.assertEqual(card.returncode, 0, card.stderr)
        self.assertIn("export-can-minimal.yaml", card.stdout)

    # 合成DBC：两条报文、带中文注释与取值表；PackCur的Invalid原始码16383经0.1倍、-600偏移得到解码值。
    DBC_LINES = [
        'VERSION ""',
        '',
        'NS_ :',
        '',
        'BS_:',
        '',
        'BU_: BMS',
        '',
        'BO_ 428 BMS1: 8 BMS',
        ' SG_ PackCur : 0|16@1+ (0.1,-600) [-600|1038.3] "A" Vector__XXX',
        ' SG_ PackVol : 16|16@1+ (0.1,0) [0|1000] "V" Vector__XXX',
        '',
        'BO_ 911 BMS6: 8 BMS',
        ' SG_ ChrgSta : 0|3@1+ (1,0) [0|7] "" Vector__XXX',
        '',
        'CM_ SG_ 428 PackCur "电池包实时电流";',
        'CM_ SG_ 911 ChrgSta "充电状态";',
        'BA_DEF_ BO_  "GenMsgCycleTime" INT 0 65535;',
        'BA_DEF_DEF_  "GenMsgCycleTime" 0;',
        'BA_ "GenMsgCycleTime" BO_ 428 10;',
        'VAL_ 428 PackCur 16383 "Invalid" ;',
        'VAL_ 911 ChrgSta 0 "不充电" 2 "充电中" 7 "Invalid" ;',
    ]

    def write_dbc(self, name, encoding):
        """写一份合成DBC。参数: name文件名；encoding文本编码（gbk或utf-8）。返回: Path。异常: 写入失败。"""
        path = self.bundle / name
        path.write_bytes((chr(10).join(self.DBC_LINES) + chr(10)).encode(encoding))
        return path

    def test_dbc_query_lists_signals_with_readable_text_and_decoded_codes(self):
        """dbc查询按关键词列信号；GBK与UTF-8中文注释、取值表都可读，取值表给出与解码一致的值。参数：无。返回：无。异常：断言失败。

        构造：同一份合成DBC分别存为GBK与UTF-8。PackCur的Invalid原始码16383换算后的值必须与解码真实报文
        得到的值完全相同，写invalid_values时才能命中；关键词可命中中文取值文字（“充电中”）。不读取任何日志。
        """
        import cantools
        tools = run_path(str(self.bundle / "lookup.py"))
        for encoding in ("gbk", "utf-8"):
            with self.subTest(encoding=encoding):
                path = self.write_dbc(f"bench-{encoding}.dbc", encoding)
                rows = tools["dbc_signals"](str(path), ["cur"])
                self.assertEqual([row["signal"] for row in rows], ["PackCur"])
                row = rows[0]
                self.assertEqual((row["frame_id"], row["message"], row["unit"], row["cycle_time_ms"], row["comment"]),
                                 ("0x1AC", "BMS1", "A", 10, "电池包实时电流"))
                # 用同一份DBC解码一帧原始码为16383的真实报文，得到分析运行会看到的值。
                database = cantools.database.load_string(path.read_bytes().decode(encoding), database_format="dbc")
                decoded = database.decode_message(428, (16383).to_bytes(2, "little") + bytes(6), decode_choices=False)
                self.assertEqual(row["choices"], [dict(raw=16383, value=decoded["PackCur"], label="Invalid")])
                # auto_invalid与分析运行的默认判定一致：Invalid码自动排除，解码区间就是该码的解码值（FIX-INVALID-01）。
                self.assertEqual(row["auto_invalid"], [dict(raw=[16383, 16383], label="Invalid",
                                                            value=[decoded["PackCur"], decoded["PackCur"]])])
                state, = tools["dbc_signals"](str(path), ["充电中"])
                self.assertEqual(state["signal"], "ChrgSta")
                self.assertEqual([item["label"] for item in state["choices"]], ["不充电", "充电中", "Invalid"])

    def test_dbc_query_without_keywords_lists_messages_and_cli_reports_misses(self):
        """不加关键词时每条报文一行；命令行无命中时stdout为[]、退出码1、stderr给出改关键词的提示。参数：无。返回：无。异常：断言失败。"""
        import os
        import subprocess
        import sys
        tools = run_path(str(self.bundle / "lookup.py"))
        path = self.write_dbc("bench-overview.dbc", "gbk")
        self.assertEqual([(row["frame_id"], row["signals"]) for row in tools["dbc_signals"](str(path))],
                         [("0x1AC", ["PackCur", "PackVol"]), ("0x38F", ["ChrgSta"])])
        # dbc查询需要能导入chronaxis；测试在源码树运行，通过PYTHONPATH提供，不用隔离模式。
        environment = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        command = [sys.executable, "-X", "utf8", str(self.bundle / "lookup.py"), "dbc", str(path), "--match"]
        run = subprocess.run(command + ["zzzz"], capture_output=True, encoding="utf8", env=environment)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(json.loads(run.stdout), [])
        self.assertIn("zzzz", run.stderr)
        hit = subprocess.run(command + ["vol"], capture_output=True, encoding="utf8", env=environment)
        self.assertEqual(hit.returncode, 0, hit.stderr)
        self.assertEqual([row["signal"] for row in json.loads(hit.stdout)], ["PackVol"])


if __name__ == "__main__":
    unittest.main()
