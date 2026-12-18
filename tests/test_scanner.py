"""测试案例组 1：工程扫描器（4 个用例）。

验证扫描器能真实发现 .eprj3 入口、原理图/PCB 数据、BOM 与网表文件，
并对非法路径给出正确异常。
"""
import unittest
from pathlib import Path

from eprj3_doctor.scanner import ProjectScanner

from ._helper import FIXTURES


class TestScanner(unittest.TestCase):
    def setUp(self) -> None:
        self.scanner = ProjectScanner()

    def test_discover_eprj3_entry(self) -> None:
        info = self.scanner.scan(FIXTURES / "good_project")
        self.assertEqual(info.eprj3_files, ["prompt-badge.eprj3"])

    def test_discover_sch_and_pcb(self) -> None:
        info = self.scanner.scan(FIXTURES / "good_project")
        self.assertEqual(info.sch_files, ["sch/main.sch"])
        self.assertEqual(info.pcb_files, ["pcb/main.pcb"])

    def test_discover_bom_and_netlist(self) -> None:
        info = self.scanner.scan(FIXTURES / "good_project")
        self.assertIn("BOM.csv", info.bom_files)
        self.assertIn("netlist.json", info.netlist_files)

    def test_missing_path_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.scanner.scan(FIXTURES / "does_not_exist")


if __name__ == "__main__":
    unittest.main()
