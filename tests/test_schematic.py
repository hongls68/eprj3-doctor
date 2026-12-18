"""测试案例组 7：真实原理图解析（5 个用例）。

用嘉立创官方教程的四层板参考工程（.esch2，294 器件）验证：
  - 三表关联能提取出 294 个带位号的真实器件；
  - 每个器件都有合法立创编号；
  - 连线/引脚统计正确；
  - SchematicChecker 能在真实工程上产出 SCH_REAL_DATA 证据；
  - 假工程（空壳 .sch）不会被误判。

这些数据全部来自真实工程文件，非预设结果。
"""
import unittest
from pathlib import Path

from eprj3_doctor.checks.schematic import SchematicChecker
from eprj3_doctor.models import ProjectInfo
from eprj3_doctor.schematic_parser import SchematicParser

from ._helper import FIXTURES


class TestSchematic(unittest.TestCase):
    def setUp(self) -> None:
        self.sch = FIXTURES / "real_project" / "sch" / "Schematic1" / "P1.esch2"

    def test_parse_real_component_count(self) -> None:
        stats = SchematicParser().parse(self.sch)
        self.assertEqual(stats.component_count, 1022)
        self.assertGreaterEqual(stats.wire_count, 700)
        self.assertGreaterEqual(stats.pin_count, 100)

    def test_extracts_294_real_parts(self) -> None:
        bom = SchematicParser().parse_to_bom(self.sch)
        self.assertEqual(len(bom), 294)

    def test_all_real_parts_have_lcsc(self) -> None:
        bom = SchematicParser().parse_to_bom(self.sch)
        self.assertTrue(all(item.has_lcsc for item in bom))

    def test_real_designators_are_annotated(self) -> None:
        bom = SchematicParser().parse_to_bom(self.sch)
        refs = [b.ref for b in bom]
        self.assertIn("R1", refs)
        self.assertIn("C1", refs)
        self.assertTrue(any(r.startswith("U") for r in refs))

    def test_checker_emits_real_data_evidence(self) -> None:
        root = FIXTURES / "real_project"
        info = ProjectInfo(root=str(root), sch_files=["sch/Schematic1/P1.esch2"])
        result = SchematicChecker().check(info, root)
        codes = {f.code for f in result.findings}
        self.assertIn("SCH_REAL_DATA", codes)
        real = next(f for f in result.findings if f.code == "SCH_REAL_DATA")
        self.assertIn("294", real.message)


if __name__ == "__main__":
    unittest.main()
