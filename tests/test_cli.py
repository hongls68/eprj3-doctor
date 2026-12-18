"""测试案例组 3：CLI 与报告渲染（4 个用例）。

验证命令行入口的退出码语义、JSON 可序列化性、
文本报告内容以及内置自检。
"""
import json
import unittest

from eprj3_doctor.cli import main
from eprj3_doctor.report import render_json, render_text

from ._helper import FIXTURES, scan_and_check


class TestCLI(unittest.TestCase):
    def test_check_good_exit_zero(self) -> None:
        code = main(["check", str(FIXTURES / "good_project")])
        self.assertEqual(code, 0)

    def test_check_bad_exit_nonzero(self) -> None:
        code = main(["check", str(FIXTURES / "bad_bom_project")])
        self.assertEqual(code, 1)

    def test_json_report_is_valid(self) -> None:
        report = scan_and_check(FIXTURES / "good_project")
        data = json.loads(render_json(report))
        self.assertTrue(data["passed"])
        self.assertEqual(data["summary"]["errors"], 0)

    def test_text_report_contains_health(self) -> None:
        report = scan_and_check(FIXTURES / "good_project")
        text = render_text(report)
        self.assertIn("健康分", text)
        self.assertIn("体检结论", text)


if __name__ == "__main__":
    unittest.main()
