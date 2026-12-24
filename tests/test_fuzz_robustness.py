"""测试案例组 12：fuzz 鲁棒性（工业级门禁）。

目标：任何畸形/随机/截断的用户文件都不能让 eprj3-doctor 崩溃——
解析器必须把一切异常转化为 Finding（报告级失败），而不是抛未捕获异常。
真实用户会拿到编码损坏、半截导出、手工改坏的 BOM/网表/原理图文件，
工具的底线是"能报错但绝不带崩自己"。

方法：
  - 手工构造的边界语料（空文件/纯二进制/截断 JSON/类型错乱 JSON 等）
  - 固定种子（seed=20270212）的伪随机语料，可复现、可入库
  - 断言：check()/parse() 不抛异常；返回值结构合法
"""
from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path

from eprj3_doctor.checks.bom import BOMChecker
from eprj3_doctor.checks.netlist import NetlistChecker
from eprj3_doctor.checks.schematic import SchematicChecker
from eprj3_doctor.models import CheckResult, ProjectInfo, Severity
from eprj3_doctor.schematic_parser import SchematicParseError, SchematicParser

SEED = 20270212

# 手工边界语料：每种都是历史上真实踩过的坑或常见损坏形态
HAND_CRAFTED = {
    "empty": b"",
    "nul_bytes": b"\x00" * 64,
    "lone_bracket": b"[",
    "lone_close_bracket": b"]\n",
    "unclosed_bracket": b"[NET_NAME\nU1-1\n",
    "json_truncated": b'{"nets": [{"net": "GND", "pin',
    "json_open_brace": b"{",
    "json_array_garbage": b"[1, 2, ",
    "json_deep_nest": b'{"a": ' * 50 + b"1" + b"}" * 50,
    "bare_quote": b'"',
    "backslash": b"\\\n\\\n",
    "bom_only": b"\xef\xbb\xbf",
    "gbk_mojibake": b"\xb1\xbb\xbe\xfc\x2c\xd6\xd0\xce\xc4\xc1\xd0\n",  # "编号,中文列" GBK
    "cr_only": b"line1\rline2\rline3",
    "mixed_newlines": b"a,b\r\n\rc\nd,,e\r,\n,,\n",
    "csv_quoted_break": b'"ref,"unclosed\n"x\n',
    "tab_bomb": b"\t".join([b"a"] * 5000),
    "null_separator": b"a\x00b\x00c\nref\x00\n",
    "huge_line": b"ref,name\n" + b"x" * 100000 + b"\n",
    "surrogate_escape": b'{"net": "\\ud800", "pins": ["U1-1"]}',
    "enet_no_components": b'{"version": "1.0"}',
    "enet_bad_components": b'{"components": [1, 2, 3]}',
    "enet_pinmap_str": b'{"components": {"c1": {"pinInfoMap": "notadict"}}}',
    "esch2_no_pipe": b'{"type":"COMPONENT","id":1}\n' * 20,
    "esch2_bad_json_head": b"{bad json||{}}\n",
    "esch2_payload_list": b'{"type":"ATTR","id":1}||[1,2,3]\n',
}


def _random_corpus(n: int, rng: random.Random) -> list[bytes]:
    """固定种子的伪随机语料：可打印碎片 + 结构字符 + 控制字节混合。"""
    alphabet = (
        b"[]{}\"',;\t\r\n|\\0 \x00\xff\xfe"
        b"ABCabc0123-netNET.,;" + "名称位号,,;".encode()
    )
    out: list[bytes] = []
    for _ in range(n):
        size = rng.choice([0, 1, 8, 64, 512, 4096])
        chunk = bytes(rng.choice(alphabet) for _ in range(size))
        out.append(chunk)
    # 再加几条"半合法"结构体：JSON 骨架 + 随机尾巴
    for tail_len in (1, 16, 256):
        tail = bytes(rng.choice(b"[]{}\"',:0123456789 ") for _ in range(tail_len))
        out.append(b'{"nets": [{"net": "GND", "pins": [' + tail)
        out.append(b'{"components": {"c1": {"props": {"Designator": "U1"' + tail)
    return out


class FuzzHarness:
    """把语料写成临时文件并喂给指定检查器；任何未捕获异常都会让用例失败。"""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def cleanup(self) -> None:
        self._tmp.cleanup()

    def run_bom(self, data: bytes, name: str = "BOM.csv") -> CheckResult:
        (self.root / name).write_bytes(data)
        info = ProjectInfo(root=str(self.root), bom_files=[name])
        return BOMChecker().check(info, self.root)

    def run_netlist(self, data: bytes, name: str = "net.net") -> CheckResult:
        (self.root / name).write_bytes(data)
        info = ProjectInfo(root=str(self.root), netlist_files=[name])
        return NetlistChecker().check(info, self.root)

    def run_schematic(self, data: bytes, name: str = "main.esch2") -> CheckResult:
        (self.root / name).write_bytes(data)
        info = ProjectInfo(root=str(self.root), sch_files=[name])
        return SchematicChecker().check(info, self.root)


def _assert_result(result: CheckResult) -> None:
    """返回值结构合法性：findings 全部带严重级别与稳定代码。"""
    assert isinstance(result.findings, list)
    for f in result.findings:
        assert isinstance(f.severity, Severity), f"非 Severity: {f!r}"
        assert f.code and isinstance(f.code, str), f"缺 code: {f!r}"


class TestBomFuzz(unittest.TestCase):
    """BOM 解析器（CSV）：畸形输入必须转化为 Finding，不得抛异常。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = FuzzHarness()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.h.cleanup()

    def test_hand_crafted_corpus(self) -> None:
        for label, data in HAND_CRAFTED.items():
            with self.subTest(corpus=label):
                result = self.h.run_bom(data)
                _assert_result(result)

    def test_random_corpus(self) -> None:
        rng = random.Random(SEED)
        for i, data in enumerate(_random_corpus(40, rng)):
            with self.subTest(index=i):
                result = self.h.run_bom(data)
                _assert_result(result)

    def test_truncated_valid_csv(self) -> None:
        valid = "位号,名称,封装,立创编号\nR1,10k,0603,C25804\nC1,100n,0603,C14663\n".encode()
        for cut in range(len(valid) + 1):
            result = self.h.run_bom(valid[:cut])
            _assert_result(result)

    def test_xlsx_garbage(self) -> None:
        """XLSX 扩展名 + 垃圾内容：openpyxl 异常必须被吞为 Finding。"""
        data = b"PK\x03\x04" + b"\x00" * 100  # 假 zip 魔数
        result = self.h.run_bom(data, name="BOM.xlsx")
        _assert_result(result)


class TestNetlistFuzz(unittest.TestCase):
    """网表解析器（JSON/.enet/文本/Protel 括号四族）：畸形输入不得崩溃。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = FuzzHarness()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.h.cleanup()

    def test_hand_crafted_corpus(self) -> None:
        for label, data in HAND_CRAFTED.items():
            with self.subTest(corpus=label):
                result = self.h.run_netlist(data)
                _assert_result(result)

    def test_random_corpus(self) -> None:
        rng = random.Random(SEED + 1)
        for i, data in enumerate(_random_corpus(40, rng)):
            with self.subTest(index=i):
                result = self.h.run_netlist(data)
                _assert_result(result)

    def test_truncated_valid_json_netlist(self) -> None:
        valid = json.dumps([
            {"net": "GND", "pins": ["U1-1", "C1-2"]},
            {"net": "VCC", "pins": ["U1-2", "C1-1"]},
        ]).encode()
        for cut in range(len(valid) + 1):
            result = self.h.run_netlist(valid[:cut])
            _assert_result(result)

    def test_type_confused_json_entries(self) -> None:
        """JSON 合法但结构错乱：pins 是数字/嵌套/None 等。"""
        payloads = [
            '[{"net": "GND", "pins": 123}]',
            '[{"net": "GND", "pins": null}]',
            '[{"net": null, "pins": [["deep"]]}]',
            '[["not", "a", "dict"]]',
            '[1, 2, 3]',
            '{"nets": "a string"}',
            '{"nets": 42}',
            '{"nets": [null, {"net": "X"}]}',
        ]
        for payload in payloads:
            with self.subTest(payload=payload[:40]):
                result = self.h.run_netlist(payload.encode())
                _assert_result(result)

    def test_enet_type_confusion(self) -> None:
        """.enet 判定通过但内部结构错乱。"""
        payloads = [
            '{"components": {"c1": {"pinInfoMap": {"1": "notadict"}}}}',
            '{"components": {"c1": {"pinInfoMap": {"1": {"net": 5}}}}}',
            '{"components": {"c1": {"props": "str", "pinInfoMap": {"1": {"net": "GND"}}}}}',
            '{"components": {"c1": {"pinInfoMap": {"1": {"number": null, "net": null}}}}}',
        ]
        for payload in payloads:
            with self.subTest(payload=payload[:40]):
                result = self.h.run_netlist(payload.encode())
                _assert_result(result)


class TestSchematicFuzz(unittest.TestCase):
    """.esch2 解析器：畸形行/类型错乱 payload 不得抛未捕获异常
    （SchematicParseError 是契约内异常，SchematicChecker 必须接住）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = FuzzHarness()
        cls.parser = SchematicParser()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.h.cleanup()

    def test_hand_crafted_corpus(self) -> None:
        for label, data in HAND_CRAFTED.items():
            with self.subTest(corpus=label):
                result = self.h.run_schematic(data)
                _assert_result(result)

    def test_random_corpus(self) -> None:
        rng = random.Random(SEED + 2)
        for i, data in enumerate(_random_corpus(40, rng)):
            with self.subTest(index=i):
                result = self.h.run_schematic(data)
                _assert_result(result)

    def test_type_confused_records(self) -> None:
        """.esch2 逐行 JSON：head/payload 各字段类型错乱。"""
        lines = [
            '{"type":"COMPONENT"}||{"partId": []}',
            '{"type":"COMPONENT","id": {"nested": "obj"}}||{"partId": {"x": 1}}',
            '{"type":"ATTR","id":1}||{"key": ["k"], "value": "v", "parentId": "p"}',
            '{"type":"ATTR","id":1}||{"key": 42, "value": 42, "parentId": 42}',
            '{"type":"ATTR","id":1}||null',
            '{"type":"ATTR","id":1}||"a string payload"',
            '{"type": 999,"id":1}||{}',
            '||empty head',
            '{"type":"COMPONENT","id":1}||',
        ]
        data = ("\n".join(lines) + "\n").encode()
        result = self.h.run_schematic(data)
        _assert_result(result)

    def test_parser_direct_only_allows_contract_error(self) -> None:
        """直接调 SchematicParser.parse：只允许 SchematicParseError。"""
        rng = random.Random(SEED + 3)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "main.esch2"
            for data in _random_corpus(30, rng):
                path.write_bytes(data)
                try:
                    stats = self.parser.parse(path)
                    # 聚合路径也必须可跑（BOMItem 构造不崩）
                    self.assertIsInstance(stats.real_bom, list)
                except SchematicParseError:
                    pass  # 契约内异常

    def test_truncated_valid_esch2(self) -> None:
        valid = (
            b'{"type":"COMPONENT","id":"c1"}||{"partId":"s1"}\n'
            b'{"type":"ATTR","id":"a1"}||{"key":"Designator","value":"R1","parentId":"c1"}\n'
            b'{"type":"WIRE","id":"w1"}||{"x":1}\n'
        )
        result = self.h.run_schematic(valid[:40])
        _assert_result(result)


if __name__ == "__main__":
    unittest.main()
