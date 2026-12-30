"""测试案例组 8：AI 画电路（draw）—— 解析 / 校验 / 写入链路 / CLI（mock，不消耗 key）。

用 mock_lceda_pro.py 的 eprj3-draw-* 分支 + mock HTTP 验证：
  - JSON 提取容忍 ```json 围栏与前后解释文字；
  - 本地确定性校验器的各类拒绝（未知编号、位号重复、非法旋转、越界、重叠、短路）；
  - 旋转引脚坐标公式与真机实测一致；
  - 写入链路：器件 add+update 补齐属性、导线带 net、落盘计数、网表逐引脚一致；
  - CLI：--dry-run 退出码、成功/失败路径、验证记录字段且不泄露 API key。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import eprj3_doctor.cli as cli
from eprj3_doctor.cli_bridge import CLIStatus, LCedaBridge
from eprj3_doctor.draw import (
    DEVICE_CATALOG,
    DrawError,
    build_draw_prompt,
    build_draw_record,
    clean_properties,
    extract_json,
    generate_and_validate,
    inspect_esch2,
    netlist_pin_map,
    pin_absolute,
    rotate_offset,
    validate_circuit,
    verify_disk,
    verify_netlist_against,
)

MOCK = Path(__file__).resolve().parent / "mock_lceda_pro.py"


def _good_circuit() -> dict:
    """3 器件最小电路：J1 接 VCC，R1 限流，LED1 接地。"""
    return {
        "components": [
            {"lcsc": "C2908600", "designator": "J1", "x": 300, "y": 420, "rotation": 0},
            {"lcsc": "C25804", "designator": "R1", "x": 460, "y": 420, "rotation": 0},
            {"lcsc": "C2286", "designator": "LED1", "x": 620, "y": 420, "rotation": 0},
        ],
        "nets": [
            {"name": "VCC", "pins": ["J1.1", "R1.1"]},
            {"name": "LED_A", "pins": ["R1.2", "LED1.1"]},
            {"name": "GND", "pins": ["J1.2", "LED1.2"]},
        ],
    }


class _MockDrawBridge(LCedaBridge):
    """mock CLI + 临时工程根目录，模拟真机从建工程到落盘的全过程。"""

    def __init__(self, projects_dir: str | None = None) -> None:
        super().__init__(executable=["python"], timeout=30)
        self._projects_dir = projects_dir

    def _cmd(self, args: list[str]) -> list[str]:
        return [sys.executable, str(MOCK), *args]


class TestDrawParsingAndGeometry(unittest.TestCase):
    def test_extract_json_fenced_and_prose(self) -> None:
        raw = _good_circuit()
        text = "这是电路：\n```json\n" + json.dumps(raw, ensure_ascii=False) + "\n```\n说明：..."
        self.assertEqual(extract_json(text), raw)
        self.assertEqual(extract_json(json.dumps(raw)), raw)
        self.assertEqual(extract_json("前缀 {乱} 正文 " + json.dumps(raw) + " 结尾"), raw)
        with self.assertRaises(DrawError):
            extract_json("模型只说了话，没有 JSON")

    def test_rotation_matches_real_machine(self) -> None:
        # 2026-12 真机实测：rot90 (20,0)→(0,20)；rot180 (20,0)→(-20,0)；rot270 (20,0)→(0,-20)
        self.assertEqual(rotate_offset(20, 0, 0), (20, 0))
        self.assertEqual(rotate_offset(20, 0, 90), (0, 20))
        self.assertEqual(rotate_offset(20, 0, 180), (-20, 0))
        self.assertEqual(rotate_offset(20, 0, 270), (0, -20))
        r = DEVICE_CATALOG["C25804"]
        pin1 = [p for p in r.pins if p.number == "1"][0]
        pin2 = [p for p in r.pins if p.number == "2"][0]
        # R1 rot0 @ (400,300)：pin1(380,300,left) pin2(420,300,right)（真机 sch_SourcePin）
        self.assertEqual(pin_absolute(r, 400, 300, 0, pin1), (380, 300, "left"))
        self.assertEqual(pin_absolute(r, 400, 300, 0, pin2), (420, 300, "right"))
        # R2 rot90 @ (400,420)：pin1(400,400,bottom) pin2(400,440,top)
        self.assertEqual(pin_absolute(r, 400, 420, 90, pin1), (400, 400, "bottom"))
        self.assertEqual(pin_absolute(r, 400, 420, 90, pin2), (400, 440, "top"))
        # R3 rot180 @ (600,300)：pin1(620,300,right) pin2(580,300,left)
        self.assertEqual(pin_absolute(r, 600, 300, 180, pin1), (620, 300, "right"))
        self.assertEqual(pin_absolute(r, 600, 300, 180, pin2), (580, 300, "left"))
        # R4 rot270 @ (600,420)：pin1(600,440,top) pin2(600,400,bottom)
        self.assertEqual(pin_absolute(r, 600, 420, 270, pin1), (600, 440, "top"))
        self.assertEqual(pin_absolute(r, 600, 420, 270, pin2), (600, 400, "bottom"))

    def test_good_circuit_passes_with_wires(self) -> None:
        v = validate_circuit(_good_circuit())
        self.assertTrue(v.passed, [e.to_dict() for e in v.errors])
        self.assertEqual(v.summary["components"], 3)
        self.assertEqual(v.summary["nets"], 3)
        self.assertEqual(v.summary["connected_pins"], 6)
        # 每个已连引脚一条短引线，起点必须严格等于引脚连接点
        self.assertEqual(len(v.layout.wires), 6)
        for w in v.layout.wires:
            self.assertIn(w.start, [(p.x, p.y) for c in v.layout.components for p in c.pins])
            self.assertEqual(w.line[:2], [int(w.start[0]), int(w.start[1])])

    def test_prompt_contains_catalog_and_rules(self) -> None:
        text = build_draw_prompt("5V 转 3.3V 电源指示灯")
        self.assertIn("C25804", text)
        self.assertIn("C504549", text)
        self.assertIn("5V 转 3.3V 电源指示灯", text)
        self.assertIn("A4", text)
        self.assertEqual(len(DEVICE_CATALOG), 19)


class TestDrawValidation(unittest.TestCase):
    def _errors(self, circuit: dict) -> list[str]:
        return [e.code for e in validate_circuit(circuit).errors]

    def test_unknown_lcsc_rejected(self) -> None:
        c = _good_circuit()
        c["components"][0]["lcsc"] = "C999999999"
        v = validate_circuit(c)
        self.assertFalse(v.passed)
        self.assertIn("DRAW_UNKNOWN_LCSC", self._errors(c))
        self.assertIsNone(v.layout)

    def test_bad_lcsc_format_and_empty(self) -> None:
        c = _good_circuit()
        c["components"][0]["lcsc"] = "12345"
        self.assertIn("DRAW_BAD_LCSC", self._errors(c))
        self.assertIn("DRAW_EMPTY_COMPONENTS", [e.code for e in validate_circuit(
            {"components": [], "nets": []}).errors])
        self.assertIn("DRAW_EMPTY_NETS", [e.code for e in validate_circuit(
            {"components": _good_circuit()["components"], "nets": []}).errors])

    def test_designator_duplicate_and_format(self) -> None:
        c = _good_circuit()
        c["components"][1]["designator"] = "J1"
        self.assertIn("DRAW_DUP_DESIGNATOR", self._errors(c))
        c = _good_circuit()
        c["components"][1]["designator"] = "R?"
        self.assertIn("DRAW_BAD_DESIGNATOR", self._errors(c))

    def test_bad_rotation_and_coords(self) -> None:
        c = _good_circuit()
        c["components"][1]["rotation"] = 45
        self.assertIn("DRAW_BAD_ROTATION", self._errors(c))
        c = _good_circuit()
        c["components"][1]["x"] = 12.5
        self.assertIn("DRAW_BAD_COORD", self._errors(c))

    def test_out_of_bounds_and_overlap(self) -> None:
        c = _good_circuit()
        c["components"][0]["x"] = 1200   # 锚点直接越出 A4 图框（x 上限 1160）
        self.assertIn("DRAW_OUT_OF_BOUNDS", self._errors(c))
        c = _good_circuit()
        c["components"][1]["x"] = 310    # 与 J1 外框重叠
        self.assertIn("DRAW_OVERLAP", self._errors(c))
        # 越界 + 未连接器件的引线终点越界
        c = _good_circuit()
        c["components"][1]["x"] = 1120   # R1 右引脚 1140 + 引线 30 = 1170 > 1160
        self.assertIn("DRAW_OUT_OF_BOUNDS", self._errors(c))

    def test_unknown_pin_and_duplicate_pin_and_bad_net_name(self) -> None:
        c = _good_circuit()
        c["nets"][0]["pins"] = ["J1.1", "R1.9"]
        self.assertIn("DRAW_BAD_PIN_REF", self._errors(c))
        c = _good_circuit()
        c["nets"][1]["pins"] = ["R1.2", "LED1.1", "R1.2"]
        self.assertIn("DRAW_DUP_PIN", self._errors(c))
        c = _good_circuit()
        c["nets"][2]["pins"] = ["J1.2", "LED1.2", "LED1.1"]   # LED1.1 已在 LED_A
        self.assertIn("DRAW_DUP_PIN", self._errors(c))
        c = _good_circuit()
        c["nets"][0]["name"] = "VCC 5V"
        self.assertIn("DRAW_BAD_NET_NAME", self._errors(c))
        c = _good_circuit()
        c["nets"][1]["name"] = "VCC"
        self.assertIn("DRAW_DUP_NET", self._errors(c))
        c = _good_circuit()
        c["nets"][0]["pins"] = []
        self.assertIn("DRAW_EMPTY_NET", self._errors(c))

    def test_short_circuit_by_stub_collision(self) -> None:
        """两个网络引线的终点重合（外框不重叠）→ 拒绝（会短路）。"""
        c = {
            "components": [
                {"lcsc": "C25804", "designator": "R1", "x": 300, "y": 420, "rotation": 0},
                {"lcsc": "C25804", "designator": "R2", "x": 400, "y": 420, "rotation": 0},
            ],
            "nets": [
                {"name": "A", "pins": ["R1.2"]},   # R1.2 在 (320,420)，引线到 (350,420)
                {"name": "B", "pins": ["R2.1"]},   # R2.1 在 (380,420)，引线向左到 (350,420)
            ],
        }
        v = validate_circuit(c)
        self.assertFalse(v.passed)
        self.assertIn("DRAW_STUB_COLLISION", [e.code for e in v.errors])
        # 引线终点落在未连接引脚上也会被拒绝
        c2 = {
            "components": [
                {"lcsc": "C25804", "designator": "R1", "x": 300, "y": 420, "rotation": 0},
                {"lcsc": "C2286", "designator": "LED1", "x": 370, "y": 420, "rotation": 0},
            ],
            "nets": [
                {"name": "A", "pins": ["R1.2"]},          # 引线终点 (350,420)
                {"name": "B", "pins": ["LED1.1"]},        # LED1 的 K 脚 (350,420) 未接网络
            ],
        }
        v2 = validate_circuit(c2)
        self.assertFalse(v2.passed)
        self.assertIn("DRAW_STUB_COLLISION", [e.code for e in v2.errors])

    def test_schema_garbage(self) -> None:
        self.assertIn("DRAW_SCHEMA", [e.code for e in validate_circuit("not a dict").errors])
        self.assertIn("DRAW_SCHEMA", self._errors({"components": "x", "nets": []}))


class TestDrawWriteChain(unittest.TestCase):
    def test_clean_properties_removes_reserved_keys(self) -> None:
        raw = {
            "Supplier Part": "C25804", "Value": "10kΩ", "Designator": "R?",
            "Symbol": "abc", "Device": "d", "Footprint": "f", "FootprintName": None,
            "Unique ID": "gge1", "Devices": "[]", "Footprints": "[]",
            "SymbolName": None, "DeviceName": None, "Empty": "", "Note": None,
        }
        cleaned = clean_properties(raw, "C25804")
        for bad in ("Symbol", "Device", "Footprint", "FootprintName", "Unique ID",
                    "Devices", "Footprints", "SymbolName", "DeviceName", "Designator",
                    "Empty", "Note"):
            self.assertNotIn(bad, cleaned)
        self.assertEqual(cleaned["Supplier Part"], "C25804")
        self.assertEqual(cleaned["Value"], "10kΩ")
        # 缺 Supplier Part 时用查库编号补齐
        self.assertEqual(clean_properties({"Value": "1k"}, "C21190")["Supplier Part"], "C21190")

    def test_mock_write_and_verify_disk_netlist(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            os.environ["MOCK_DRAW_DIR"] = str(Path(td) / "mockstate")
            try:
                v = validate_circuit(_good_circuit())
                self.assertTrue(v.passed)
                bridge = _MockDrawBridge(str(Path(td) / "lceda-projects"))
                from eprj3_doctor.draw import write_to_eda
                ev = write_to_eda("ai-draw-test", v.layout, bridge=bridge)
                self.assertTrue(ev["ok"], ev["errors"])
                proj = Path(ev["eprj3_path"])
                self.assertTrue(proj.is_file())
                disk = inspect_esch2(proj)
                self.assertEqual(disk["designators"], ["J1", "LED1", "R1"])
                self.assertEqual(disk["components"], 3)
                self.assertEqual(disk["wires"], 6)
                self.assertEqual(disk["nets"], ["GND", "LED_A", "VCC"])
                self.assertEqual(disk["net_attrs"], 6)
                self.assertEqual(disk["tmp_files"], [])
                self.assertEqual(verify_disk(disk, v.layout), [])
                # 网表逐引脚一致
                net = ev["steps"]["netlist"]
                self.assertTrue(net["checked"])
                self.assertEqual(net["mismatches"], [])
                self.assertEqual(net["pin_nets"]["R1.1"], "VCC")
                self.assertEqual(net["pin_nets"]["R1.2"], "LED_A")
                self.assertEqual(net["pin_nets"]["LED1.2"], "GND")
                # 写入载荷里的器件属性不含保留键
                comps = ev["steps"]["write"]["steps"]["components"]
                self.assertTrue(all(c["added"] and c["updated"] for c in comps))
            finally:
                os.environ.pop("MOCK_DRAW_DIR", None)

    def test_force_overwrites_existing_eda_project_dir(self) -> None:
        """同名工程已存在时：force=True 先清旧目录，避免真机 DUPLICATE_DESIGNATOR。"""
        with tempfile.TemporaryDirectory() as td:
            os.environ["MOCK_DRAW_DIR"] = str(Path(td) / "mockstate")
            try:
                projects = Path(td) / "mockstate" / "projects"
                stale = projects / "ai-draw-test" / "stale.txt"
                stale.parent.mkdir(parents=True, exist_ok=True)
                stale.write_text("stale", encoding="utf-8")
                v = validate_circuit(_good_circuit())
                bridge = _MockDrawBridge(str(projects))
                from eprj3_doctor.draw import write_to_eda
                ev = write_to_eda("ai-draw-test", v.layout, bridge=bridge, force=True)
                self.assertTrue(ev["ok"], ev["errors"])
                self.assertFalse(stale.exists(), "旧工程目录应在新建前被清掉")
                self.assertTrue((projects / "ai-draw-test" / "ai-draw-test.eprj3").is_file())
            finally:
                os.environ.pop("MOCK_DRAW_DIR", None)

    def test_netlist_mismatch_detected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            os.environ["MOCK_DRAW_DIR"] = str(Path(td) / "mockstate")
            try:
                v = validate_circuit(_good_circuit())
                bridge = _MockDrawBridge(str(Path(td) / "lceda-projects"))
                from eprj3_doctor.draw import write_to_eda
                ev = write_to_eda("ai-draw-bad", v.layout, bridge=bridge)
                proj = Path(ev["eprj3_path"])
                # 人为把期望网络改错，验证网表核对能发现不一致
                wrong = dict(v.layout.pin_nets)
                wrong["R1.1"] = "GND"
                net = verify_netlist_against(bridge, proj, wrong, attempts=1)
                self.assertTrue(net["checked"])
                self.assertEqual(len(net["mismatches"]), 1)
                self.assertEqual(net["mismatches"][0]["pin"], "R1.1")
            finally:
                os.environ.pop("MOCK_DRAW_DIR", None)

    def test_disk_mismatch_detected_by_verify_disk(self) -> None:
        v = validate_circuit(_good_circuit())
        disk = {
            "designators": ["J1", "R1"], "components": 2, "wires": 6,
            "nets": ["GND", "LED_A", "VCC"], "net_attrs": 6,
            "tmp_files": ["sch/Schematic1/P1.esch2.1.1.tmp"],
        }
        errs = verify_disk(disk, v.layout)
        self.assertTrue(any("位号" in e for e in errs))
        self.assertTrue(any("器件数" in e for e in errs))
        self.assertTrue(any("临时文件" in e for e in errs))

    def test_netlist_pin_map_parses_enet(self) -> None:
        txt = json.dumps({"components": {
            "gge1": {
                "props": {"Designator": "R1"},
                "pinInfoMap": {
                    "1": {"number": "1", "net": "VCC"},
                    "2": {"number": "2", "net": ""},
                },
            },
            "gge2": {"props": {"Designator": "C1"},
                     "pinInfoMap": {"1": {"number": "1", "net": "VCC"}}},
        }})
        m = netlist_pin_map(txt)
        self.assertEqual(m, {"R1.1": "VCC", "R1.2": "", "C1.1": "VCC"})
        with self.assertRaises(DrawError):
            netlist_pin_map('{"not":"enet"}')

    def test_inspect_esch2_ignores_library_placeholder_designators(self) -> None:
        """真机 .esch2 会带库符号定义的占位 ATTR（无 parentId 的 R?/CN?/U?），不能计入器件。"""
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo"
            (proj / "sch" / "Schematic1").mkdir(parents=True)
            (proj / "demo.eprj3").write_text("{}", encoding="utf-8")
            lines = [
                # 库符号定义里的占位属性：parentId 为空
                json.dumps({"type": "ATTR", "id": "p1"}) + "||" +
                json.dumps({
                    "parentId": "", "key": "Designator", "value": "R?", "x": None, "y": None,
                }) + "|",
                json.dumps({"type": "ATTR", "id": "p2"}) + "||" +
                json.dumps({"parentId": "", "key": "Designator", "value": "CN?"}) + "|",
                # 器件库符号定义里的占位属性：parentId 指向符号 partId
                # （不是工程里的 COMPONENT 实例）
                json.dumps({"type": "ATTR", "id": "p3"}) + "||" +
                json.dumps({"parentId": "KT-0603R.1", "partId": "KT-0603R.1",
                            "key": "Designator", "value": "LED?"}) + "|",
                # 图框是伪 COMPONENT，不计入器件
                json.dumps({"type": "COMPONENT", "id": "frame1"}) + "||" +
                json.dumps({"partId": "A4.1", "x": 0, "y": 0,
                            "attrs": {"DeviceName": "Drawing-Symbol"}}) + "|",
                # 真实器件实例：COMPONENT 属性含 Designator 且 ATTR 挂着 parentId
                json.dumps({"type": "COMPONENT", "id": "c1"}) + "||" +
                json.dumps({"partId": "R.1", "x": 100, "y": 100, "attrs": {}}) + "|",
                json.dumps({"type": "ATTR", "id": "a1"}) + "||" +
                json.dumps({"parentId": "c1", "key": "Designator", "value": "R1",
                            "x": 90, "y": 110}) + "|",
                json.dumps({"type": "WIRE", "id": "w1"}) + "||" +
                json.dumps({"groupId": "", "locked": False}) + "|",
                json.dumps({"type": "ATTR", "id": "n1"}) + "||" +
                json.dumps({"parentId": "w1", "key": "NET", "value": "VCC"}) + "|",
            ]
            (proj / "sch" / "Schematic1" / "P1.esch2").write_text(
                "\n".join(lines) + "\n", encoding="utf-8"
            )
            d = inspect_esch2(proj / "demo.eprj3")
            self.assertEqual(d["designators"], ["R1"])
            self.assertEqual(d["components"], 1)
            self.assertEqual(d["wires"], 1)
            self.assertEqual(d["nets"], ["VCC"])
            self.assertEqual(d["net_attrs"], 1)
            # 同一文件交给原理图解析器（check 用）：库占位位号 LED? 同样不能算成器件
            from eprj3_doctor.schematic_parser import SchematicParser
            bom = SchematicParser().parse_to_bom(proj / "sch" / "Schematic1" / "P1.esch2")
            self.assertEqual([b.ref for b in bom], ["R1"])

    def test_generate_and_validate_mock_http_bad_json(self) -> None:
        body = json.dumps({"model": "deepseek-chat",
                           "choices": [{"message": {"content": "我不知道怎么画"}}],
                           "usage": {"prompt_tokens": 10, "completion_tokens": 4}}).encode("utf-8")
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__ = mock.Mock(return_value=resp)
        resp.__exit__ = mock.Mock(return_value=False)
        with mock.patch("urllib.request.urlopen", return_value=resp) as m:
            out = generate_and_validate("随便画一个", provider="deepseek", api_key="sk-test")
        self.assertFalse(out.validation.passed)
        self.assertEqual(out.validation.errors[0].code, "DRAW_BAD_JSON")
        self.assertEqual(out.api_model, "deepseek-chat")
        req = m.call_args[0][0]
        payload = json.loads(req.data.decode("utf-8"))
        self.assertIn("C25804", payload["messages"][1]["content"])
        self.assertNotIn("sk-test", json.dumps(build_draw_record(out, "cmd"), ensure_ascii=False))

    def test_generate_and_validate_mock_http_good(self) -> None:
        content = "```json\n" + json.dumps(_good_circuit(), ensure_ascii=False) + "\n```"
        body = json.dumps({
            "model": "deepseek-chat",
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 400, "completion_tokens": 180},
        }).encode("utf-8")
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__ = mock.Mock(return_value=resp)
        resp.__exit__ = mock.Mock(return_value=False)
        with mock.patch("urllib.request.urlopen", return_value=resp):
            out = generate_and_validate("5V 电源指示灯", provider="deepseek", api_key="sk-test")
        self.assertTrue(out.validation.passed)
        rec = build_draw_record(out, "python -m eprj3_doctor draw ...", dry_run=True)
        self.assertTrue(rec["passed"])
        r = rec["results"][0]
        for field in ("provider", "vendor", "model", "model_version", "test_sample",
                      "expected_result", "actual_result", "run_command", "passed",
                      "elapsed_seconds", "prompt_tokens", "completion_tokens"):
            self.assertIn(field, r)
        self.assertTrue(r["actual_result"]["validation_passed"])
        self.assertIn("circuit", rec)
        self.assertIn("layout", rec)
        self.assertEqual(rec["mode"], "dry-run")


class TestDrawCLI(unittest.TestCase):
    def _run_main(self, argv: list[str], td: str, key: bool = True):
        class _Mock(_MockDrawBridge):
            @classmethod
            def detect(cls, name=None, timeout=15) -> CLIStatus:
                return CLIStatus(
                    available=True, executable="mock", version="mock-4.1.128", note="mock"
                )

        env = {"MOCK_DRAW_DIR": str(Path(td) / "mockstate")}
        if key:
            env["DEEPSEEK_API_KEY"] = "sk-test"
        with mock.patch.object(cli, "LCedaBridge", _Mock), \
                mock.patch.dict(os.environ, env):
            return cli.main(argv)

    def _mock_response(self, content: str):
        body = json.dumps({
            "model": "deepseek-chat",
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 80},
        }).encode("utf-8")
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__ = mock.Mock(return_value=resp)
        resp.__exit__ = mock.Mock(return_value=False)
        return resp

    def test_cli_requires_request(self) -> None:
        code = cli.main(["draw"])
        self.assertEqual(code, 2)

    def test_cli_catalog(self) -> None:
        self.assertEqual(cli.main(["draw", "--catalog"]), 0)

    def test_cli_dry_run_success_and_record(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "record.json"
            resp = self._mock_response(json.dumps(_good_circuit(), ensure_ascii=False))
            with mock.patch("urllib.request.urlopen", return_value=resp):
                code = self._run_main(
                    ["draw", "测试需求", "--provider", "deepseek", "--dry-run", "--out", str(out)],
                    td,
                )
            self.assertEqual(code, 0)
            rec = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(rec["mode"], "dry-run")
            self.assertTrue(rec["passed"])
            self.assertNotIn("sk-test", out.read_text(encoding="utf-8"))

    def test_cli_dry_run_invalid_circuit_returns_1(self) -> None:
        bad = _good_circuit()
        bad["components"][0]["lcsc"] = "C000000000"
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "record.json"
            resp = self._mock_response(json.dumps(bad, ensure_ascii=False))
            with mock.patch("urllib.request.urlopen", return_value=resp):
                code = self._run_main(
                    ["draw", "测试需求", "--provider", "deepseek", "--dry-run", "--out", str(out)],
                    td,
                )
            self.assertEqual(code, 1)
            rec = json.loads(out.read_text(encoding="utf-8"))
            self.assertFalse(rec["passed"])
            self.assertIn("DRAW_UNKNOWN_LCSC",
                          [e["code"] for e in rec["results"][0]["actual_result"]["errors"]])

    def test_cli_missing_key_returns_1(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "record.json"
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DEEPSEEK_API_KEY", None)
                code = self._run_main(
                    ["draw", "测试需求", "--provider", "deepseek", "--dry-run", "--out", str(out)],
                    td, key=False)
            self.assertEqual(code, 1)
            rec = json.loads(out.read_text(encoding="utf-8"))
            self.assertIn("error", rec)
            self.assertFalse(rec["passed"])

    def test_cli_end_to_end_write_and_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "record.json"
            target = Path(td) / "ai_draw_sample"
            resp = self._mock_response(json.dumps(_good_circuit(), ensure_ascii=False))
            with mock.patch("urllib.request.urlopen", return_value=resp):
                code = self._run_main(
                    ["draw", "测试需求", "--provider", "deepseek", "--project", str(target),
                     "--out", str(out)], td)
            self.assertEqual(code, 0)
            # 工程名只允许字母/数字/中划线：目录名 ai_draw_sample → 工程名 ai-draw-sample
            self.assertTrue((target / "ai-draw-sample.eprj3").is_file())
            rec = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(rec["mode"], "eda")
            self.assertTrue(rec["passed"])
            self.assertTrue(rec["eda"]["ok"])
            self.assertTrue(rec["check"]["passed"])
            self.assertEqual(rec["eda"]["steps"]["disk"]["designators"], ["J1", "LED1", "R1"])
            self.assertEqual(rec["eda"]["steps"]["netlist"]["mismatches"], [])


if __name__ == "__main__":
    unittest.main()
