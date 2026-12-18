"""测试案例组 6：live 命令端到端（2 个用例）。

用 mock CLI 注入 cli.LCedaBridge，走真正的 live 子命令全流程：
detect -> export_all(invoke) -> 一致性校验 -> 报告。
验证"装了真 CLI 后能直接工作"这条核心承诺。
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import eprj3_doctor.cli as cli
from eprj3_doctor.cli_bridge import CLIStatus, LCedaBridge

from ._helper import FIXTURES
from .test_cli_bridge import MOCK


def mock_bridge_class() -> type[LCedaBridge]:
    """构造一个 detect 报可用、_cmd 前置 mock 脚本的 bridge 类。"""
    class MockBridge(LCedaBridge):
        def _cmd(self, args: list[str]) -> list[str]:
            return [sys.executable, str(MOCK), *args]

        @classmethod
        def detect(cls, name="lceda-pro", timeout=15) -> CLIStatus:
            return CLIStatus(available=True, executable="mock", version="mock-4.1.118", note="mock")
    return MockBridge


class TestLive(unittest.TestCase):
    def test_live_good_project_passes(self) -> None:
        eprj3 = FIXTURES / "good_project" / "prompt-badge.eprj3"
        with tempfile.TemporaryDirectory() as td:
            report_path = Path(td) / "report.json"
            with patch.object(cli, "LCedaBridge", mock_bridge_class()):
                code = cli.main([
                    "live", str(eprj3), "-o", td,
                    "-f", "json", "--report-out", str(report_path),
                ])
            self.assertEqual(code, 0)
            data = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(data["passed"])
            checker_names = {r["checker"] for r in data["results"]}
            self.assertIn("consistency", checker_names)
            cons = [f["code"] for r in data["results"]
                    if r["checker"] == "consistency" for f in r["findings"]]
            self.assertIn("CONS_BOM_MATCH", cons)
            self.assertIn("CONS_NET_MATCH", cons)
            self.assertIn("CONS_DRC_PASS", cons)

    def test_live_cli_missing_returns_2(self) -> None:
        eprj3 = FIXTURES / "good_project" / "prompt-badge.eprj3"
        class MissingBridge(LCedaBridge):
            @classmethod
            def detect(cls, name="lceda-pro", timeout=15) -> CLIStatus:
                return CLIStatus(available=False, note="not installed")
        with patch.object(cli, "LCedaBridge", MissingBridge):
            code = cli.main(["live", str(eprj3)])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
