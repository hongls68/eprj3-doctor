"""原理图检查器：直接解析真实 .esch2 工程数据。

这是"真实接入 .eprj3 工程数据"的核心检查器，不依赖 EDA 登录或 CLI 会话：
  - 找到工程里的真实 .esch2 原理图文件；
  - 用 SchematicParser 三表关联提取 294 个真实器件；
  - 校验位号唯一性、立创编号合法性、未标注位号（R?/C?）；
  - 把真实统计写入报告 meta。

对假工程（空壳 .sch）自动跳过，避免误报。
"""
from __future__ import annotations

from pathlib import Path

from ..models import CheckResult, Finding, ProjectInfo, Severity
from ..schematic_parser import SchematicParser, SchematicParseError
from .base import Checker


class SchematicChecker(Checker):
    name = "schematic"

    def check(self, info: ProjectInfo, root: Path) -> CheckResult:
        findings: list[Finding] = []
        parser = SchematicParser()

        # 只处理真实 .esch2 文件
        real_sch = [rel for rel in info.sch_files if rel.lower().endswith(".esch2")]
        if not real_sch:
            return CheckResult(checker=self.name, findings=[])

        for rel in real_sch:
            full = root / rel
            try:
                stats = parser.parse(full)
            except (SchematicParseError, OSError) as exc:
                findings.append(Finding(
                    severity=Severity.WARNING,
                    code="SCH_PARSE_FAILED",
                    message=f"无法解析真实原理图 {rel}: {exc}",
                    location=rel,
                    suggestion="确认文件为嘉立创EDA专业版 4.x 的 .esch2 格式。",
                ))
                continue

            real_bom = stats.real_bom

            # 真实统计作为 INFO 证据写入报告
            findings.append(Finding(
                severity=Severity.INFO,
                code="SCH_REAL_DATA",
                message=(f"真实原理图解析成功：{stats.component_count} 个 COMPONENT、"
                         f"{len(real_bom)} 个带位号器件、{stats.wire_count} 条连线、"
                         f"{stats.pin_count} 个引脚。"),
                location=rel,
                suggestion="",
            ))

            # 立创编号合法性（真实数据）
            missing_lcsc = [c for c in real_bom if not c.has_lcsc]
            if missing_lcsc:
                refs = ", ".join(c.ref for c in missing_lcsc[:10])
                findings.append(Finding(
                    severity=Severity.ERROR,
                    code="SCH_MISSING_LCSC",
                    message=f"真实原理图中 {len(missing_lcsc)} 个器件缺少立创编号: {refs}。",
                    location=rel,
                    suggestion="在嘉立创EDA中为这些器件选择立创商城型号。",
                ))

            # 未标注位号（R?/C?/U?）
            unannotated = [c for c in real_bom if c.ref.endswith("?")]
            if unannotated:
                refs = ", ".join(c.ref for c in unannotated[:10])
                findings.append(Finding(
                    severity=Severity.WARNING,
                    code="SCH_UNANNOTATED",
                    message=f"真实原理图中 {len(unannotated)} 个器件位号未标注（含 ?）: {refs}。",
                    location=rel,
                    suggestion="在嘉立创EDA中执行「标注位号」（Annotate）后重新保存。",
                ))

            # 位号重复（真实数据）
            from collections import Counter
            refs = [c.ref for c in real_bom if c.ref and not c.ref.endswith("?")]
            for ref, cnt in Counter(refs).items():
                if cnt > 1:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="SCH_DUPLICATE_REF",
                        message=f"真实原理图中位号 {ref} 重复 {cnt} 次。",
                        location=f"{rel} :: {ref}",
                        suggestion="重新标注位号确保唯一。",
                    ))

        return CheckResult(checker=self.name, findings=findings)
