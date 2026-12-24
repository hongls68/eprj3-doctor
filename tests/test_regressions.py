"""回归测试组：锁定本轮审计修复的问题，防止回退。

覆盖 9 个修复点：
  P1 check 非法路径干净报错（exit 2，不裸抛 traceback）
  P2 BOM 列名匹配：立创编号列不得被位号候选抢占
  P3 BOM 重复位号：合并单元格 "C1,C3" 拆 token 后查重
  P4 一致性校验位号对比：逗号合并位号正确拆分
  P5 网表检查器：解析嘉立创 .enet 真实格式（components+pinInfoMap）
  P6 一致性校验：.enet JSON 内容按网络归属提取网络名
  P7 网表 JSON：GBK 编码不崩溃、pins=null 不崩溃
  P8 BOM CSV：GBK/GB18030 回退解码
  Protel [NETNAME] 声明行不被 "[" 开头的 JSON 嗅探误吞
  Bug #10 网表检查器解析 Protel 括号格式（声明行+引脚行），不误报 NET_EMPTY
  Bug #14 非 UTF-8 控制台（cp1252 等）中文输出不再 UnicodeEncodeError 崩溃
  Bug #15 BOM 含 NUL 字节不崩溃（Python 3.9/3.10 csv 模块直接抛错）
"""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import eprj3_doctor.cli as cli
from eprj3_doctor.checks.bom import BOMChecker
from eprj3_doctor.checks.consistency import ConsistencyChecker
from eprj3_doctor.checks.netlist import NetlistChecker
from eprj3_doctor.scanner import ProjectScanner

from ._helper import FIXTURES


def _run_checker(checker, root: Path) -> list:
    """扫描工程并运行单个检查器，返回 findings。"""
    info = ProjectScanner().scan(root)
    return checker.check(info, root).findings


def _codes(findings) -> set[str]:
    return {f.code for f in findings}


class TestCliBadPath(unittest.TestCase):
    """P1：非法路径必须干净报错（exit 2），不得裸抛 traceback。"""

    def test_missing_path_returns_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = cli.main(["check", str(Path(tempfile.gettempdir()) / "no_such_dir_xyz")])
        self.assertEqual(code, 2)
        self.assertIn("错误", err.getvalue())

    def test_file_as_project_returns_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = cli.main(["check", str(FIXTURES / "good_project" / "prompt-badge.eprj3")])
        self.assertEqual(code, 2)


class TestBomColumnMatching(unittest.TestCase):
    """P2：立创编号列排在位号列前面时，位号匹配不得抢占立创编号列。"""

    def _bom_csv(self, text: str) -> Path:
        d = Path(tempfile.mkdtemp())
        (d / "BOM.csv").write_text(text, encoding="utf-8-sig")
        (d / "p.eprj3").write_text("{}", encoding="utf-8")
        return d

    def test_lcsc_column_before_ref_column(self) -> None:
        # 立创编号在前：旧实现的"编号"子串候选会把立创编号列
        # 错当位号列，同型号两行电阻会被误报 BOM_DUPLICATE_REF
        d = self._bom_csv(
            "序号,立创编号,位号,名称\n"
            "1,C25804,R1,电阻10k\n"
            "2,C25804,R2,电阻10k\n"
            "3,C14663,C1,电容\n"
        )
        codes = _codes(_run_checker(BOMChecker(), d))
        self.assertNotIn("BOM_DUPLICATE_REF", codes)
        self.assertNotIn("BOM_MISSING_LCSC", codes)

    def test_standard_column_order_still_works(self) -> None:
        d = self._bom_csv(
            "位号,名称,立创编号\n"
            "R1,电阻10k,\n"  # 故意缺立创编号 → 应报 MISSING
        )
        codes = _codes(_run_checker(BOMChecker(), d))
        self.assertIn("BOM_MISSING_LCSC", codes)


class TestBomDuplicateTokenSplit(unittest.TestCase):
    """P3：合并位号单元格拆 token 后查重。"""

    def test_duplicate_across_merged_cells(self) -> None:
        d = Path(tempfile.mkdtemp())
        (d / "BOM.csv").write_text(
            "位号,立创编号\n\"C1,C3\",C25804\nC3,C14663\n", encoding="utf-8"
        )
        (d / "p.eprj3").write_text("{}", encoding="utf-8")
        findings = _run_checker(BOMChecker(), d)
        dup = [f for f in findings if f.code == "BOM_DUPLICATE_REF"]
        self.assertTrue(dup, "合并单元格 C3 与独立行 C3 重复应被检出")
        self.assertIn("C3", dup[0].message)


class TestBomGbkFallback(unittest.TestCase):
    """P8：GBK/GB18030 编码的 BOM CSV 回退解码。"""

    def test_gbk_csv_parsed(self) -> None:
        d = Path(tempfile.mkdtemp())
        content = "位号,立创编号,名称\nR1,C25804,厚膜电阻\nR2,,缺编号\n"
        (d / "BOM.csv").write_bytes(content.encode("gbk"))
        (d / "p.eprj3").write_text("{}", encoding="utf-8")
        findings = _run_checker(BOMChecker(), d)
        codes = _codes(findings)
        self.assertNotIn("BOM_READ_FAILED", codes)
        # R2 缺立创编号应被检出（说明 GBK 解码后逐行校验生效）
        self.assertIn("BOM_MISSING_LCSC", codes)


class TestEnetNetlist(unittest.TestCase):
    """P5：嘉立创 .enet（components+pinInfoMap）真实网表格式解析。"""

    ENET = {
        "version": "2.0.0",
        "projectId": "x" * 16,
        "components": {
            "c1": {
                "props": {"Designator": "R1"},
                "pinInfoMap": {
                    "1": {"number": "1", "net": "GND"},
                    "2": {"number": "2", "net": "LONE_NET"},
                },
            },
            "c2": {
                "props": {"Designator": "U1"},
                "pinInfoMap": {
                    "1": {"number": "1", "net": "GND"},
                    "3": {"number": "3", "net": ""},
                },
            },
        },
    }

    def _project_with(self, name: str, content: str) -> Path:
        d = Path(tempfile.mkdtemp())
        (d / name).write_text(content, encoding="utf-8")
        (d / "p.eprj3").write_text("{}", encoding="utf-8")
        return d

    def test_enet_json_in_net_file_parsed(self) -> None:
        # 真实导出就叫 netlist.cli.net——扩展名 .net 但内容是 JSON
        d = self._project_with("netlist.net", json.dumps(self.ENET))
        findings = _run_checker(NetlistChecker(), d)
        codes = _codes(findings)
        self.assertNotIn("NET_NO_NODES", codes)
        self.assertNotIn("NET_READ_FAILED", codes)
        self.assertIn("NET_SINGLE_PIN", codes)          # LONE_NET 只有 R1-2
        self.assertIn("NET_UNCONNECTED_PINS", codes)    # U1-3 net 为空
        single = next(f for f in findings if f.code == "NET_SINGLE_PIN")
        self.assertIn("LONE_NET", single.message)
        self.assertIn("R1-2", single.message)

    def test_enet_net_names_via_consistency(self) -> None:
        """P6：一致性校验从 .enet 提取网络名。"""
        nets = ConsistencyChecker._net_names_from_data(json.loads(json.dumps(self.ENET)))
        self.assertEqual(nets, {"GND", "LONE_NET"})

    def test_protel_bracket_not_swallowed_by_json_sniff(self) -> None:
        # "[GND]" 开头的 Protel 声明文件不得被 JSON 嗅探误吞
        d = self._project_with("netlist.net", "[GND]\n[3V3]\n")
        findings = _run_checker(NetlistChecker(), d)
        codes = _codes(findings)
        self.assertNotIn("NET_READ_FAILED", codes)
        self.assertNotIn("NET_NO_NODES", codes)
        # GND/3V3 各只有声明没有引脚行 → 按简化文本是 0 引脚网络
        self.assertIn("NET_EMPTY", codes)


class TestNetlistRobustness(unittest.TestCase):
    """P7：GBK JSON 网表与 pins=null 不崩溃。"""

    def _project_with(self, name: str, raw: bytes) -> Path:
        d = Path(tempfile.mkdtemp())
        (d / name).write_bytes(raw)
        (d / "p.eprj3").write_text("{}", encoding="utf-8")
        return d

    def test_gbk_json_netlist_no_crash(self) -> None:
        payload = json.dumps(
            {"nets": [{"net": "地", "pins": ["R1-1"]}]}, ensure_ascii=False
        ).encode("gbk")
        findings = _run_checker(NetlistChecker(), self._project_with("netlist.json", payload))
        codes = _codes(findings)
        self.assertNotIn("NET_READ_FAILED", codes)
        self.assertIn("NET_SINGLE_PIN", codes)

    def test_pins_null_no_crash(self) -> None:
        payload = json.dumps([{"net": "GND", "pins": None}]).encode("utf-8")
        findings = _run_checker(NetlistChecker(), self._project_with("netlist.json", payload))
        codes = _codes(findings)
        self.assertNotIn("NET_READ_FAILED", codes)
        self.assertIn("NET_EMPTY", codes)


class TestNetlistBracketFormat(unittest.TestCase):
    """Bug #10：网表检查器必须正确解析 Protel 括号格式。

    历史 bug：_parse_net_text 只认"每行一个网络"的简化格式，
    ``[GND]`` 声明行被当成"网络名 [GND]、0 引脚"而误报 NET_EMPTY
    （mock CLI 与部分真实导出用这种格式）。修复后括号格式按
    声明行 + 归属其后的引脚行解析。
    """

    def _project_with(self, content: str) -> Path:
        d = Path(tempfile.mkdtemp())
        (d / "netlist.net").write_text(content, encoding="utf-8")
        (d / "p.eprj3").write_text("{}", encoding="utf-8")
        return d

    def test_bracket_with_pins_no_false_empty(self) -> None:
        # 括号格式：声明行 + 其下引脚行
        # 期望：GND(2脚)/3V3(2脚) 正常解析，不误报 NET_EMPTY
        d = self._project_with(
            "[GND]\nU1-GND C1-2 R2-2\n"
            "[3V3]\nU1-VDD C1-1 R1-1\n"
        )
        codes = _codes(_run_checker(NetlistChecker(), d))
        self.assertNotIn("NET_EMPTY", codes)
        self.assertNotIn("NET_NO_NODES", codes)
        self.assertNotIn("NET_READ_FAILED", codes)

    def test_bracket_dangling_net_detected(self) -> None:
        # 括号格式 + 悬空网络（只有 1 个引脚）→ 必须检出 NET_SINGLE_PIN
        d = self._project_with("[GND]\nU1-GND C1-2\n[LONE]\nR1-1\n")
        findings = _run_checker(NetlistChecker(), d)
        single = [f for f in findings if f.code == "NET_SINGLE_PIN"]
        self.assertTrue(single, "LONE 网络只有 1 个引脚，应被检出悬空")
        self.assertIn("LONE", single[0].message)
        self.assertNotIn("NET_EMPTY", _codes(findings))

    def test_bracket_inline_pins(self) -> None:
        # 内联格式：[NETNAME] pin1 pin2 写在同一行
        d = self._project_with("[GND] U1-1 C1-2\n[3V3] U1-2\n")
        findings = _run_checker(NetlistChecker(), d)
        codes = _codes(findings)
        self.assertNotIn("NET_EMPTY", codes)
        # 3V3 只有 1 个引脚 → NET_SINGLE_PIN
        single = [f for f in findings if f.code == "NET_SINGLE_PIN"]
        self.assertTrue(single)
        self.assertIn("3V3", single[0].message)

    def test_simple_format_unaffected(self) -> None:
        # 简化格式回归保护：每行 "网络名 pin1 pin2" 不受括号逻辑影响
        d = self._project_with("GND U1-GND C1-2\n3V3 U1-VDD\n")
        findings = _run_checker(NetlistChecker(), d)
        single = [f for f in findings if f.code == "NET_SINGLE_PIN"]
        self.assertTrue(single)
        self.assertIn("3V3", single[0].message)

    def test_consistency_inline_bracket_net_names(self) -> None:
        # 一致性校验同样要认内联括号格式（曾因 fullmatch 误判返回空集）
        d = Path(tempfile.mkdtemp())
        net_file = d / "netlist.net"
        net_file.write_text("[GND] U1-1 C1-2\n[3V3] U1-2\n", encoding="utf-8")
        nets = ConsistencyChecker._net_names(net_file)
        self.assertEqual(nets, {"GND", "3V3"})


class TestConsistencyCommaRefs(unittest.TestCase):
    """P4：位号对比按逗号/分号/空白全拆。"""

    def test_comma_merged_refs_compared_per_token(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "proj"
            root.mkdir()
            (root / "p.eprj3").write_text("{}", encoding="utf-8")
            (root / "BOM.csv").write_text(
                "位号,立创编号\nR1,C25804\n", encoding="utf-8"
            )
            exp = Path(td) / "export"
            exp.mkdir()
            # 真实工程有 R1,R2 两个位号（逗号合并写法）
            (exp / "BOM.cli.csv").write_text(
                "Designator\tSupplier Part\nR1,R2\tC25804\n", encoding="utf-8"
            )
            info = ProjectScanner().scan(root)
            findings = ConsistencyChecker(exp).check(info, root).findings
            codes = _codes(findings)
            # 只应报"真实工程新增 R2"，不应把 "R1,R2" 整体当位号
            self.assertIn("CONS_BOM_MISSING_REFS", codes)
            self.assertNotIn("CONS_BOM_STALE_REFS", codes)
            added = next(f for f in findings if f.code == "CONS_BOM_MISSING_REFS")
            self.assertIn("R2", added.message)


class TestConsoleEncodingHardening(unittest.TestCase):
    """Bug #14 回归：非 UTF-8 控制台中文输出不崩溃。

    CI Windows runner 是西文 locale（cp1252），中文 print 会抛
    UnicodeEncodeError。_harden_stdio 把错误策略改为 replace 后，
    不可编码字符降级为 '?'，工具绝不崩溃。本测试在子进程里用
    PYTHONIOENCODING=cp1252 真实复现该环境。
    """

    def test_selftest_survives_cp1252_console(self) -> None:
        import os
        import subprocess
        import sys as _sys

        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        proc = subprocess.run(
            [_sys.executable, "-m", "eprj3_doctor", "selftest"],
            capture_output=True, env=env, timeout=120,
        )
        # 加固前：UnicodeEncodeError -> 退出码 1；加固后：必须 0
        self.assertEqual(proc.returncode, 0,
                         msg=f"stderr: {proc.stderr.decode('utf-8', 'replace')[:500]}")
        self.assertIn(b"SELFTEST OK", proc.stdout)

    def test_harden_stdio_tolerates_non_reconfigure_stream(self) -> None:
        """StringIO 等无 reconfigure 的流：_harden_stdio 必须静默跳过。"""
        import sys as _sys

        from eprj3_doctor.cli import _harden_stdio

        buf = io.StringIO()
        old_out, old_err = _sys.stdout, _sys.stderr
        try:
            _sys.stdout = buf
            _sys.stderr = buf
            _harden_stdio()  # 不应抛异常
            print("中文输出测试")  # StringIO 接受任意字符
        finally:
            _sys.stdout, _sys.stderr = old_out, old_err
        self.assertIn("中文输出测试", buf.getvalue())


class TestBomNulByteRegression(unittest.TestCase):
    """Bug #15 回归：BOM 含 NUL 字节不得崩溃。

    Python 3.9/3.10 的 csv 模块遇 NUL 直接抛 _csv.Error: line contains NUL
    （3.11+ 才放开该限制）。_read_csv 必须把 csv.Error 降级为 Finding。
    """

    def test_nul_bytes_bom_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "BOM.csv").write_bytes(
                "位号,名称,立创编号\nR\x001,10k,C25804\n".encode()
            )
            findings = _run_checker(BOMChecker(), root)
            # 跨版本不变量：不崩溃且至少产出一条可诊断输出
            # （3.9/3.10: BOM_READ_FAILED；3.11+: NUL 触发 BOM_BAD_REF_FORMAT）
            self.assertTrue(findings, "NUL 字节 BOM 必须产出至少一条 finding")


if __name__ == "__main__":
    unittest.main()
