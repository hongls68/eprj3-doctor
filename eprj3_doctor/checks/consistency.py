"""一致性校验检查器：把 CLI 从真实工程导出的数据当作"真相"，
与工程目录里的静态导出文件对比，检出偏差。

这是"真实接入 EDA 工程数据"的核心证据来源：
  - CLI 导出（BOM / 网表 / DRC）来自运行中的真实工程；
  - 静态文件是工程目录里已有的导出物；
  - 两者位号集合 / 网络名集合不一致 → 静态导出已过时或漏改；
  - DRC 有违规 → 直接作为 ERROR 报出。

仅在用户提供 CLI 导出目录（--cli-export-dir）时启用。
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from ..models import CheckResult, Finding, ProjectInfo, Severity
from .base import Checker

_LCSC_RE = re.compile(r"C\d{3,10}", re.IGNORECASE)


def _looks_protel_bracket(text: str) -> bool:
    """首个非空行是否以 [NETNAME] 开头（Protel 声明格式）。

    用 match 而非 fullmatch：内联格式 ``[GND] U1-1 C1-2``
    声明行后跟引脚，整行不是纯 [NETNAME]，但仍是括号格式。
    """
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        return bool(re.match(r"\[[^\]]+\]", line))
    return False


class ConsistencyChecker(Checker):
    name = "consistency"

    def __init__(self, cli_export_dir: str | Path) -> None:
        self.cli_export_dir = Path(cli_export_dir)

    def check(self, info: ProjectInfo, root: Path) -> CheckResult:
        findings: list[Finding] = []
        cli_dir = self.cli_export_dir
        if not cli_dir.is_dir():
            return CheckResult(checker=self.name, findings=[Finding(
                severity=Severity.WARNING,
                code="CONS_DIR_MISSING",
                message=f"CLI 导出目录不存在: {cli_dir}",
                location=str(cli_dir),
                suggestion="先运行 eprj3_doctor 的 live 导出，或检查 --cli-export-dir 路径。",
            )])

        # 1) DRC 违规检查（CLI 真跑出来的）
        drc_candidates = list(cli_dir.glob("DRC*.json"))
        if drc_candidates:
            drc_path = drc_candidates[0]
            try:
                drc = json.loads(drc_path.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError) as exc:
                findings.append(Finding(
                    severity=Severity.WARNING, code="CONS_DRC_PARSE",
                    message=f"无法解析 CLI DRC 报告: {exc}", location=str(drc_path),
                ))
            else:
                passed = bool(drc.get("passed"))
                violations = drc.get("violations") or []
                count = int(drc.get("violationCount", len(violations)))
                if not passed or count > 0:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="CONS_DRC_VIOLATIONS",
                        message=f"真实工程 DRC 检查未通过：{count} 处违规。",
                        location=str(drc_path.relative_to(cli_dir.parent)),
                        suggestion="在嘉立创EDA中修复这些违规后重新导出工程数据。",
                    ))
                else:
                    findings.append(Finding(
                        severity=Severity.INFO, code="CONS_DRC_PASS",
                        message="真实工程 DRC 检查通过（CLI 实测）。",
                        location=str(drc_path.name),
                    ))

        # 2) BOM 位号集合对比
        cli_bom = self._first_file(cli_dir, ("BOM*.csv", "*.cli.csv"))
        static_bom = next(
            (root / rel for rel in info.bom_files if rel.lower().endswith(".csv")),
            None,
        )
        if cli_bom and static_bom and static_bom.exists():
            cli_refs = self._bom_refs(cli_bom)
            static_refs = self._bom_refs(static_bom)
            if cli_refs and static_refs:
                missing = sorted(static_refs - cli_refs)   # 静态有、真实工程没有
                added = sorted(cli_refs - static_refs)     # 真实工程有、静态没同步
                if missing:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="CONS_BOM_STALE_REFS",
                        message=(
                            f"静态 BOM 含 {len(missing)} 个真实工程已不存在的位号: "
                            f"{', '.join(missing[:10])}。"
                        ),
                        location=str(static_bom.relative_to(root)),
                        suggestion="重新从嘉立创EDA导出 BOM，覆盖工程目录里的旧文件。",
                    ))
                if added:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="CONS_BOM_MISSING_REFS",
                        message=(
                            f"真实工程新增了 {len(added)} 个位号，静态 BOM 未同步: "
                            f"{', '.join(added[:10])}。"
                        ),
                        location=str(static_bom.relative_to(root)),
                        suggestion="重新导出 BOM 以包含最新器件。",
                    ))
                if not missing and not added:
                    findings.append(Finding(
                        severity=Severity.INFO, code="CONS_BOM_MATCH",
                        message="静态 BOM 与真实工程 BOM 位号一致。",
                        location=str(static_bom.relative_to(root)),
                    ))

        # 3) 网表网络名集合对比
        cli_net = self._first_file(cli_dir, ("netlist*.net", "netlist*.json", "*.cli.net"))
        static_net = next((root / rel for rel in info.netlist_files), None)
        if cli_net and static_net and static_net.exists():
            cli_nets = self._net_names(cli_net)
            static_nets = self._net_names(static_net)
            if cli_nets and static_nets:
                gone = sorted(static_nets - cli_nets)
                new = sorted(cli_nets - static_nets)
                if gone or new:
                    findings.append(Finding(
                        severity=Severity.WARNING,
                        code="CONS_NET_MISMATCH",
                        message=(f"网表网络名与真实工程不一致："
                                 f"静态独有 {len(gone)} 个，真实工程新增 {len(new)} 个。"),
                        location=str(static_net.relative_to(root)),
                        suggestion="重新导出网表以与最新工程保持一致。",
                    ))
                else:
                    findings.append(Finding(
                        severity=Severity.INFO, code="CONS_NET_MATCH",
                        message="静态网表与真实工程网表网络名一致。",
                        location=str(static_net.relative_to(root)),
                    ))

        if not drc_candidates and not cli_bom and not cli_net:
            findings.append(Finding(
                severity=Severity.WARNING,
                code="CONS_NO_EXPORT",
                message="CLI 导出目录内未找到任何 BOM/网表/DRC 产物。",
                location=str(cli_dir),
                suggestion="确认 live 导出成功，或检查导出目录。",
            ))

        return CheckResult(checker=self.name, findings=findings)

    @staticmethod
    def _first_file(directory: Path, patterns: tuple[str, ...]) -> Path | None:
        for pat in patterns:
            matches = sorted(directory.glob(pat))
            if matches:
                return matches[0]
        return None

    @staticmethod
    def _bom_refs(path: Path) -> set[str]:
        refs: set[str] = set()
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as fh:
                sample = fh.read(4096)
        except (OSError, UnicodeDecodeError):
            return refs
        # 自动嗅探分隔符：CLI 官方导出用 tab，静态 BOM 可能是逗号
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        except csv.Error:
            dialect = csv.excel_tab if "\t" in sample else csv.excel
        try:
            rows = [
                r for r in csv.reader(sample.splitlines(), dialect)
                if any(c.strip() for c in r)
            ]
        except csv.Error:
            return refs
        if not rows:
            return refs
        header = [c.strip().lower() for c in rows[0]]
        # 找 designator / 位号列
        ref_idx = None
        for i, h in enumerate(header):
            if "designator" in h or "位号" in h or h in ("ref", "reference", "标号"):
                ref_idx = i
                break
        if ref_idx is None:
            return refs
        for row in rows[1:]:
            if ref_idx < len(row):
                # 嘉立创导出用逗号合并位号（如 "C1,C3,C15"），必须按
                # 逗号/分号/空白全拆，否则与另一侧格式不同时误报不一致
                for token in re.split(r"[,，;；、\s]+", row[ref_idx]):
                    token = token.strip()
                    if token and token.lower() != "designator":
                        refs.add(token)
        return refs

    @staticmethod
    def _net_names(path: Path) -> set[str]:
        nets: set[str] = set()
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return nets
        # 按内容嗅探而非扩展名：嘉立创 .enet 网表扩展名是 .net
        # 但内容是 JSON，按 Protel 文本读会得到一堆垃圾"网络名"。
        # 先试 JSON 解析（单行 JSON 数组可能长得像 Protel [NETNAME]）；
        # 解析失败且首行是整行 [NETNAME] 才落到 Protel 文本分支。
        head = text.lstrip()[:1]
        if head in ("{", "["):
            try:
                return ConsistencyChecker._net_names_from_data(json.loads(text))
            except json.JSONDecodeError:
                if not _looks_protel_bracket(text):
                    return nets  # 损坏的 JSON 且非声明格式 → 空集合，比较自动跳过
        # Protel 文本：[NETNAME] 声明行 + 其后的引脚行。
        # 若样本含 [NETNAME] 格式，只认声明行，避免把引脚行误判为网络名。
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        bracketed = [re.match(r"^\[([^\]]+)\]", ln) for ln in lines]
        if any(bracketed):
            for m in bracketed:
                if m:
                    nets.add(m.group(1).strip())
            return nets
        # 否则按"每行一个网络名"的简化格式处理
        for line in lines:
            if not line.startswith((";", "#")):
                nets.add(line.split()[0])
        return nets

    @staticmethod
    def _net_names_from_data(data) -> set[str]:
        """从已解析的 JSON 网表提取网络名（简化格式 + 嘉立创 .enet）。"""
        nets: set[str] = set()
        if isinstance(data, dict):
            # .enet：网络归属在 components[].pinInfoMap[].net
            comps = data.get("components")
            if isinstance(comps, dict):
                for comp in comps.values():
                    if not isinstance(comp, dict):
                        continue
                    pin_map = comp.get("pinInfoMap")
                    if not isinstance(pin_map, dict):
                        continue
                    for info in pin_map.values():
                        if isinstance(info, dict):
                            net = str(info.get("net") or "").strip()
                            if net:
                                nets.add(net)
                if nets:
                    return nets
            data = data.get("nets", data.get("nodes", []))
        if isinstance(data, list):
            for e in data:
                if isinstance(e, dict):
                    name = e.get("net", e.get("net_name", ""))
                    if name:
                        nets.add(str(name))
        return nets
