"""测试案例组 2：检查器逻辑（6 个用例）。

覆盖完整性检查、BOM 立创编号缺失、位号重复、网表单引脚悬空，
以及健康工程应零错误、损坏工程应被拦截。
"""
import unittest

from eprj3_doctor.models import Severity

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
