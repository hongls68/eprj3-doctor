"""测试案例组 2：检查器逻辑（8 个用例）。

覆盖完整性检查、BOM 立创编号缺失、位号重复、位号格式非法、
合并位号单元格不误报、网表单引脚悬空，
以及健康工程应零错误、损坏工程应被拦截。
"""
import tempfile
import unittest
from pathlib import Path

from eprj3_doctor.checks.bom import BOMChecker
from eprj3_doctor.models import ProjectInfo, Severity

from ._helper import FIXTURES, codes, scan_and_check


class TestCheckers(unittest.TestCase):
    def test_good_project_has_no_errors(self) -> None:
        report = scan_and_check(FIXTURES / "good_project")
        self.assertEqual(report.error_count, 0, f"good 工程不应有 ERROR: {codes(report)}")
        self.assertTrue(report.passed)
        self.assertEqual(report.health_score, 100)

    def test_bad_bom_missing_lcsc(self) -> None:
        report = scan_and_check(FIXTURES / "bad_bom_project")
        self.assertIn("BOM_MISSING_LCSC", codes(report))

    def test_bad_bom_duplicate_ref(self) -> None:
        report = scan_and_check(FIXTURES / "bad_bom_project")
        self.assertIn("BOM_DUPLICATE_REF", codes(report))

    def test_bad_ref_format_detected(self) -> None:
        # 中文/纯数字/特殊符号位号应触发 BOM_BAD_REF_FORMAT（WARNING）
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "BOM.csv").write_text(
                "位号,名称,封装,立创编号\n"
                "电池,3V电池,TH,C111111\n"
                "123,电阻,0402,C25742\n"
                "R-1,电阻,0402,C25742\n",
                encoding="utf-8",
            )
            info = ProjectInfo(root=str(root), bom_files=["BOM.csv"])
            result = BOMChecker().check(info, root)
            bad = [f for f in result.findings if f.code == "BOM_BAD_REF_FORMAT"]
            self.assertEqual(len(bad), 3, f"三个非法位号都应被标记: {result.findings}")
            self.assertTrue(all(f.severity == Severity.WARNING for f in bad))
            self.assertIn("电池", bad[0].message)

    def test_merged_ref_cell_not_flagged(self) -> None:
        # 嘉立创风格合并位号单元格（C1,C3,C15 / 带后缀 U1A）不应误报
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "BOM.csv").write_text(
                "位号,名称,封装,立创编号\n"
                '"C1,C3,C15",22uF,0805,C45783\n'
                "R1A,0R,0402,C25742\n"
                "LED12,LED,0805,C111111\n",
                encoding="utf-8",
            )
            info = ProjectInfo(root=str(root), bom_files=["BOM.csv"])
            result = BOMChecker().check(info, root)
            self.assertNotIn("BOM_BAD_REF_FORMAT", {f.code for f in result.findings})

    def test_bad_netlist_single_pin(self) -> None:
        report = scan_and_check(FIXTURES / "bad_bom_project")
        self.assertIn("NET_SINGLE_PIN", codes(report))

    def test_broken_project_empty_file_detected(self) -> None:
        report = scan_and_check(FIXTURES / "broken_project")
        found = {f.code for f in report.findings if f.severity == Severity.ERROR}
        all_codes = {f.code for f in report.findings}
        self.assertIn("INT_EMPTY_FILE", found)      # 空的 .eprj3 被识别为损坏
        self.assertIn("INT_NO_SCHEMATIC", all_codes)  # 缺少原理图
        self.assertIn("INT_NO_PCB", all_codes)        # 缺少 PCB
        self.assertFalse(report.passed)

    def test_report_health_score_bounded(self) -> None:
        report = scan_and_check(FIXTURES / "broken_project")
        self.assertGreaterEqual(report.health_score, 0)
        self.assertLessEqual(report.health_score, 100)


if __name__ == "__main__":
    unittest.main()
