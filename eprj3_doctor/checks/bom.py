"""BOM 检查器：校验立创编号与位号唯一性。

真实读取嘉立创导出的 BOM 文件（CSV / 简化 XLSX），逐行解析。
重点检查：
  - 每行器件是否填写合法立创编号（C + 数字）；
  - 位号是否重复（重复位号会导致贴装错误）；
  - 位号格式是否合法（BOM_BAD_REF_FORMAT，兼容 'C1,C3' 合并位号单元格）。

支持常见中英文列名自动映射，兼容嘉立创不同版本的 BOM 导出。
"""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from ..models import BOMItem, CheckResult, Finding, ProjectInfo, Severity
from .base import Checker

# 列名候选（小写、去空格后匹配）
_REF_KEYS = ("位号", "ref", "reference", "designator", "标号", "编号")
_NAME_KEYS = ("名称", "name", "value", "器件名称", "型号")
_PKG_KEYS = ("封装", "package", "footprint", "封装名称")
_LCSC_KEYS = ("立创编号", "lcsc", "lcsc number", "c编号", "商家编号", "商城编号", "supplier part")


def _norm(header: str) -> str:
    return header.strip().lower().replace(" ", "").replace("_", "")


def _match_column(headers: list[str], candidates: tuple[str, ...]) -> int | None:
    normed = [_norm(h) for h in headers]
    for i, h in enumerate(normed):
        for cand in candidates:
            if cand.replace(" ", "") in h:
                return i
    return None


class BOMChecker(Checker):
    name = "bom"

    def check(self, info: ProjectInfo, root: Path) -> CheckResult:
        findings: list[Finding] = []

        if not info.bom_files:
            return CheckResult(checker=self.name, findings=findings)

        # 优先处理 CSV；XLSX 需 openpyxl，缺失时给出提示
        for rel in info.bom_files:
            full = root / rel
            suffix = full.suffix.lower()
            if suffix == ".csv":
                items, parse_findings = self._read_csv(full, rel)
            elif suffix in {".xlsx", ".xls"}:
                items, parse_findings = self._read_xlsx(full, rel)
            else:
                continue
            findings.extend(parse_findings)

            # 立创编号检查
            for item in items:
                if not item.has_lcsc:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="BOM_MISSING_LCSC",
                        message=f"位号 {item.ref or '<空>'} 缺少合法立创编号（应为 C+数字，如 C25804）。",
                        location=f"{rel} :: {item.ref}",
                        suggestion="在嘉立创EDA中为该器件选择立创商城有货的型号，重新导出 BOM。",
                    ))

            # 位号重复检查
            refs = [it.ref.strip() for it in items if it.ref.strip()]
            for ref, cnt in Counter(refs).items():
                if cnt > 1:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="BOM_DUPLICATE_REF",
                        message=f"位号 {ref} 在 BOM 中重复出现 {cnt} 次，会导致贴装错误。",
                        location=f"{rel} :: {ref}",
                        suggestion="检查重复行，确保每个位号唯一。",
                    ))

            # 位号格式检查：字母前缀+数字（可带后缀），如 R1、C23、U1A
            for item in items:
                bad = item.bad_ref_tokens
                if bad:
                    findings.append(Finding(
                        severity=Severity.WARNING,
                        code="BOM_BAD_REF_FORMAT",
                        message=(
                            f"位号 {item.ref} 不符合常规格式（字母前缀+数字，如 R1、C23、U1A），"
                            f"可疑片段：{bad[0]}。"
                        ),
                        location=f"{rel} :: {item.ref}",
                        suggestion="核对原理图位号命名，避免中文、纯数字或特殊符号；合并位号请用逗号分隔。",
                    ))

            # 无法识别任何行
            if not items:
                findings.append(Finding(
                    severity=Severity.WARNING,
                    code="BOM_NO_ROWS",
                    message=f"BOM 文件 {rel} 未解析出任何器件行。",
                    location=rel,
                    suggestion="确认文件为嘉立创导出的 BOM，且包含表头与数据行。",
                ))

        return CheckResult(checker=self.name, findings=findings)

    def _read_csv(self, full: Path, rel: str) -> tuple[list[BOMItem], list[Finding]]:
        findings: list[Finding] = []
        items: list[BOMItem] = []
        try:
            # 嘉立创导出可能带 BOM 头，用 utf-8-sig 兼容
            with full.open("r", encoding="utf-8-sig", newline="") as fh:
                sample = fh.read(4096)
                fh.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
                except csv.Error:
                    dialect = csv.excel
                reader = csv.reader(fh, dialect)
                rows = [row for row in reader if any(c.strip() for c in row)]
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(Finding(
                severity=Severity.WARNING,
                code="BOM_READ_FAILED",
                message=f"无法读取 BOM {rel}: {exc}",
                location=rel,
                suggestion="确认文件编码为 UTF-8 或 GBK，且未被占用。",
            ))
            return items, findings

        if not rows:
            return items, findings

        headers = rows[0]
        ref_idx = _match_column(headers, _REF_KEYS)
        lcsc_idx = _match_column(headers, _LCSC_KEYS)
        name_idx = _match_column(headers, _NAME_KEYS)
        pkg_idx = _match_column(headers, _PKG_KEYS)

        if ref_idx is None:
            findings.append(Finding(
                severity=Severity.WARNING,
                code="BOM_NO_REF_COLUMN",
                message=f"BOM {rel} 未识别到位号列，跳过逐行校验。",
                location=rel,
                suggestion="确保 BOM 表头包含'位号'或'Reference'列。",
            ))
            return items, findings

        for row in rows[1:]:
            def cell(idx: int | None) -> str:
                return row[idx].strip() if idx is not None and idx < len(row) else ""

            # 跳过表头重复行或合计行
            ref = cell(ref_idx)
            if not ref or _norm(ref) in ("合计", "total", "位号"):
                continue
            items.append(BOMItem(
                ref=ref,
                name=cell(name_idx),
                package=cell(pkg_idx),
                lcsc=cell(lcsc_idx),
                raw={headers[i]: row[i] for i in range(min(len(headers), len(row)))},
            ))

        return items, findings

    def _read_xlsx(self, full: Path, rel: str) -> tuple[list[BOMItem], list[Finding]]:
        """XLSX 解析：优先 openpyxl，缺失时给出可操作提示。"""
        findings: list[Finding] = []
        items: list[BOMItem] = []
        try:
            import openpyxl  # type: ignore
        except ImportError:
            findings.append(Finding(
                severity=Severity.INFO,
                code="BOM_XLSX_SKIPPED",
                message=f"BOM {rel} 为 XLSX 格式，未安装 openpyxl，跳过。",
                location=rel,
                suggestion="导出为 CSV 后重试，或 pip install openpyxl。",
            ))
            return items, findings

        try:
            wb = openpyxl.load_workbook(full, read_only=True, data_only=True)
            ws = wb.active
            rows = [[("" if c is None else str(c).strip()) for c in row]
                    for row in ws.iter_rows(values_only=True)]
            wb.close()
        except Exception as exc:  # noqa: BLE001 - 第三方库异常类型多样
            findings.append(Finding(
                severity=Severity.WARNING,
                code="BOM_READ_FAILED",
                message=f"无法读取 XLSX BOM {rel}: {exc}",
                location=rel,
                suggestion="确认文件未损坏且未被占用。",
            ))
            return items, findings

        if not rows:
            return items, findings

        headers = rows[0]
        ref_idx = _match_column(headers, _REF_KEYS)
        lcsc_idx = _match_column(headers, _LCSC_KEYS)
        name_idx = _match_column(headers, _NAME_KEYS)
        pkg_idx = _match_column(headers, _PKG_KEYS)
        if ref_idx is None:
            findings.append(Finding(
                severity=Severity.WARNING,
                code="BOM_NO_REF_COLUMN",
                message=f"BOM {rel} 未识别到位号列，跳过逐行校验。",
                location=rel,
                suggestion="确保表头包含'位号'或'Reference'列。",
            ))
            return items, findings

        for row in rows[1:]:
            def cell(idx: int | None) -> str:
                return row[idx].strip() if idx is not None and idx < len(row) else ""

            ref = cell(ref_idx)
            if not ref or _norm(ref) in ("合计", "total", "位号"):
                continue
            items.append(BOMItem(
                ref=ref,
                name=cell(name_idx),
                package=cell(pkg_idx),
                lcsc=cell(lcsc_idx),
                raw={headers[i]: row[i] for i in range(min(len(headers), len(row)))},
            ))
        return items, findings
