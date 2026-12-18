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

    def test_recognizes_easyeda_4x_real_formats(self) -> None:
        # 真实 4.x 工程用 .esch2/.epcb2，scanner 必须识别，
        # 否则会对真实工程误报"缺少原理图/PCB"
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            from pathlib import Path
            root = Path(td)
            (root / "sch").mkdir()
            (root / "pcb").mkdir()
            (root / "demo.eprj3").write_text("{}", encoding="utf-8")
            (root / "sch" / "P1.esch2").write_text("{}", encoding="utf-8")
            (root / "pcb" / "PCB1.epcb2").write_text("{}", encoding="utf-8")
            info = self.scanner.scan(root)
            self.assertTrue(any(f.endswith(".esch2") for f in info.sch_files))
            self.assertTrue(any(f.endswith(".epcb2") for f in info.pcb_files))


if __name__ == "__main__":
    unittest.main()
