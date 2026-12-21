"""测试案例组 4：CLI bridge 完整调用链（7 个用例）。

用 mock_lceda_pro.py 模拟官方 JSON envelope，验证：
  - doctor 探测、session 开关、invoke 双层校验；
  - invoke --code-file 从 stdin 传 JS；
  - 三个高层导出（BOM/网表/DRC）；
  - export_all 一次跑完并落盘；
  - 业务失败（ok:true 但 value 缺失）被正确拦截；
  - 命令注入用 json.dumps 转义。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from eprj3_doctor.cli_bridge import (
    CLIError,
    LCedaBridge,
    InvokeResult,
    _JS_BOM,
    _JS_NETLIST,
)

MOCK = Path(__file__).resolve().parent / "mock_lceda_pro.py"


class TestCLIBridge(unittest.TestCase):
    def _bridge(self) -> LCedaBridge:
        """把 mock 脚本前置到每条命令的轻量 bridge。"""
        class MockBridge(LCedaBridge):
            def _cmd(self, args: list[str]) -> list[str]:
                return [sys.executable, str(MOCK), *args]
        return MockBridge(executable="mock", timeout=10)

    def test_doctor_envelope(self) -> None:
        env = self._bridge().doctor()
        self.assertTrue(env["ok"])
        self.assertTrue(env["value"]["connected"])

    def test_open_returns_session_id(self) -> None:
        sid = self._bridge().open_project(headless=True)
        self.assertEqual(sid, "mock-session-0001")

    def test_session_context_manager_closes(self) -> None:
        bridge = self._bridge()
        with bridge.session() as sid:
            self.assertEqual(sid, "mock-session-0001")
        # 退出不抛异常即视为 close 被调用（mock 的 close 返回 ok）

    def test_invoke_code_file_from_stdin(self) -> None:
        result = self._bridge().invoke_file("mock-session-0001", "return 1+1;")
        self.assertTrue(result.business_ok)
        self.assertIn("echo", result.value)

    def test_export_bom_text(self) -> None:
        text = self._bridge().export_bom("mock-session-0001", bom_name="BOM")
        self.assertIn("C25742", text)
        self.assertIn("Designator", text)

    def test_export_netlist_text(self) -> None:
        text = self._bridge().export_netlist("mock-session-0001", net_name="NET")
        self.assertIn("[GND]", text)

    def test_check_drc(self) -> None:
        drc = self._bridge().check_drc("mock-session-0001")
        self.assertTrue(drc["passed"])
        self.assertEqual(drc["violationCount"], 0)

    def test_export_all_writes_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = self._bridge().export_all(out_dir=td)
            self.assertTrue(Path(out["bom_path"]).exists())
            self.assertTrue(Path(out["netlist_path"]).exists())
            self.assertTrue(Path(out["drc_path"]).exists())
            drc = json.loads(Path(out["drc_path"]).read_text(encoding="utf-8"))
            self.assertTrue(drc["passed"])

    def test_business_failure_raised(self) -> None:
        # ok:true 但 value 里没有 bomText -> 应抛 CLIError
        class BadBridge(LCedaBridge):
            def _cmd(self, args: list[str]) -> list[str]:
                # 让 invoke 返回 ok:true 但空 value
                return [sys.executable, "-c",
                        "import sys,json;sys.stdin.read();print(json.dumps({'ok':True,'value':{},'logs':[],'durationMs':1}))",
                        *args]
        bad = BadBridge(executable="x", timeout=10)
        with self.assertRaises(CLIError):
            bad.export_bom("s")

    def test_js_templates_wait_and_guard_undefined(self) -> None:
        # 网表/BOM 模板应先等画布一致，并对 undefined 返回值做保护
        self.assertIn("waitForAllDocsConsistent", _JS_BOM)
        self.assertIn("waitForAllDocsConsistent", _JS_NETLIST)
        self.assertIn("if (!bom)", _JS_BOM)
        self.assertIn("if (!f)", _JS_NETLIST)

    def test_resolve_executable_finds_installed_cli(self) -> None:
        # 若本机装了 EDA，resolve_executable 应能解析到；否则跳过
        found = LCedaBridge.resolve_executable()
        if found:
            self.assertTrue(Path(found).exists())
            self.assertTrue(Path(found).name.lower() in ("lceda-pro.exe", "easyeda-pro.exe"))
        else:
            self.assertIsNone(found)

    # ---- 国内版 LCEDA Pro 真机实测新增能力（2026-12）----

    def test_js_root_preamble_covers_both_editions(self) -> None:
        # 跨版本 API 根解析：国内版 window._EXTAPI_ROOT_ + 海外版 eda 兜底
        from eprj3_doctor.cli_bridge import _JS_ROOT
        self.assertIn("_EXTAPI_ROOT_", _JS_ROOT)
        self.assertIn("eda", _JS_ROOT)
        self.assertIn("globalThis", _JS_ROOT)

    def test_open_schematic_returns_tab(self) -> None:
        info = self._bridge().open_schematic("mock-session-0001")
        self.assertTrue(info["opened"])
        self.assertEqual(info["projectName"], "mock-project")

    def test_state_reports_mode_and_account(self) -> None:
        state = self._bridge().check_state("mock-session-0001")
        self.assertEqual(state["mode"], "half_offline")
        self.assertEqual(state["username"], "LCSC")
        self.assertFalse(state["loggedIn"])  # LCSC 是未登录占位账号
        self.assertEqual(state["projectName"], "mock-project")

    def test_export_all_includes_xlsx_and_pcb_drc(self) -> None:
        import base64 as b64
        with tempfile.TemporaryDirectory() as td:
            out = self._bridge().export_all(out_dir=td)
            self.assertEqual(out.get("skipped"), [])
            # xlsx 是合法 base64 解码后的二进制
            xlsx = Path(out["bom_xlsx_path"]).read_bytes()
            self.assertTrue(len(xlsx) > 0)
            self.assertIn(b"mock", xlsx)
            # PCB DRC 报告落盘且业务通过
            pcb = json.loads(Path(out["pcb_drc_path"]).read_text(encoding="utf-8"))
            self.assertTrue(pcb["passed"])
            self.assertEqual(pcb["categoryCount"], 0)


if __name__ == "__main__":
    unittest.main()
