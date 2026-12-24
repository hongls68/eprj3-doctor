"""测试案例组 5：一致性校验检查器（5 个用例）。

验证 CLI 导出数据与静态工程数据的对比：
  - 全部一致 -> 只有 INFO；
  - 静态 BOM 位号过时 -> CONS_BOM_STALE_REFS；
  - 真实工程新增位号 -> CONS_BOM_MISSING_REFS；
  - DRC 违规 -> CONS_DRC_VIOLATIONS；
  - 导出目录无产物 -> CONS_NO_EXPORT。
"""
import json
import tempfile
import unittest
from pathlib import Path

from eprj3_doctor.checks.consistency import ConsistencyChecker
from eprj3_doctor.scanner import ProjectScanner

from ._helper import FIXTURES


def run_consistency(root: Path, export_dir: Path) -> set[str]:
    info = ProjectScanner().scan(root)
    result = ConsistencyChecker(export_dir).check(info, root)
    return {f.code for f in result.findings}


class TestConsistency(unittest.TestCase):
    def test_all_match_returns_info(self) -> None:
        # CLI 导出的 BOM/网表与 good_project 静态文件位号/网络一致
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 与 good BOM 完全一致的位号
            (d / "BOM.cli.csv").write_text(
                "Designator\tSupplier Part\nR1\tC25742\nR2\tC25804\nC1\tC14663\nU1\tC2916772\n",
                encoding="utf-8",
            )
            # 与 good 网表一致的网络名
            (d / "netlist.cli.net").write_text(
                "[GND]\n[3V3]\n[LED_ANODE]\n", encoding="utf-8",
            )
            (d / "DRC.cli.json").write_text(
                json.dumps({"passed": True, "violationCount": 0, "violations": []}),
                encoding="utf-8",
            )
            codes = run_consistency(FIXTURES / "good_project", d)
            self.assertIn("CONS_BOM_MATCH", codes)
            self.assertIn("CONS_NET_MATCH", codes)
            self.assertIn("CONS_DRC_PASS", codes)
            self.assertNotIn("CONS_DRC_VIOLATIONS", codes)

    def test_stale_bom_refs_detected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "BOM.cli.csv").write_text(
                "Designator\tSupplier Part\nR1\tC25742\n"  # 少了 R2/U1
                "C1\tC14663\n",
                encoding="utf-8",
            )
            codes = run_consistency(FIXTURES / "good_project", d)
            self.assertIn("CONS_BOM_STALE_REFS", codes)

    def test_new_bom_refs_detected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "BOM.cli.csv").write_text(
                "Designator\tSupplier Part\nR1\tC25742\nR2\tC25804\n"
                "C1\tC14663\nU1\tC2916772\nU2\tC12345\n",  # 多了 U2
                encoding="utf-8",
            )
            codes = run_consistency(FIXTURES / "good_project", d)
            self.assertIn("CONS_BOM_MISSING_REFS", codes)

    def test_drc_violations_detected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "DRC.cli.json").write_text(
                json.dumps({
                    "passed": False, "violationCount": 2,
                    "violations": [{"rule": "Short", "type": "error"}],
                }), encoding="utf-8",
            )
            codes = run_consistency(FIXTURES / "good_project", d)
            self.assertIn("CONS_DRC_VIOLATIONS", codes)

    def test_no_export_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            codes = run_consistency(FIXTURES / "good_project", Path(td))
            self.assertIn("CONS_NO_EXPORT", codes)


if __name__ == "__main__":
    unittest.main()
