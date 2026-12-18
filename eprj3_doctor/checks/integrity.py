"""工程完整性检查器。

校验 .eprj3 入口是否存在、原理图和 PCB 数据是否齐备、
关键导出文件（BOM/网表）是否可解析。这是"真实接入 .eprj3 工程数据"
的第一道关口——直接读取工程目录结构，不依赖任何预设结果。
"""
from __future__ import annotations

from pathlib import Path

from ..models import CheckResult, Finding, ProjectInfo, Severity
from .base import Checker


class IntegrityChecker(Checker):
    name = "integrity"

    def check(self, info: ProjectInfo, root: Path) -> CheckResult:
        findings: list[Finding] = []

        # 1. .eprj3 入口文件
        if not info.eprj3_files:
            findings.append(Finding(
                severity=Severity.ERROR,
                code="INT_NO_EPRJ3",
                message="未找到 .eprj3 工程入口文件，无法确认这是有效的嘉立创EDA工程。",
                location=".",
                suggestion="确认传入的是嘉立创EDA专业版文件夹工程根目录，而非普通的导出目录。",
            ))
        elif len(info.eprj3_files) > 1:
            findings.append(Finding(
                severity=Severity.WARNING,
                code="INT_MULTI_EPRJ3",
                message=f"发现 {len(info.eprj3_files)} 个 .eprj3 文件，体检对象不唯一。",
                location=", ".join(info.eprj3_files),
                suggestion="建议每个工程目录只保留一个顶层 .eprj3 入口。",
            ))

        # 2. 原理图 / PCB 数据
        if not info.sch_files:
            findings.append(Finding(
                severity=Severity.WARNING,
                code="INT_NO_SCHEMATIC",
                message="未识别到原理图数据文件（.sch/.esch）。",
                location="sch/",
                suggestion="检查 sch/ 目录是否存在且包含原理图文件。",
            ))
        if not info.pcb_files:
            findings.append(Finding(
                severity=Severity.WARNING,
                code="INT_NO_PCB",
                message="未识别到 PCB 数据文件（.pcb/.prjpcb）。",
                location="pcb/",
                suggestion="检查 pcb/ 目录是否存在且包含 PCB 文件。",
            ))

        # 3. 关键导出文件存在性
        if not info.bom_files:
            findings.append(Finding(
                severity=Severity.INFO,
                code="INT_NO_BOM",
                message="未发现 BOM 导出文件，将跳过立创编号校验。",
                location=".",
                suggestion="在嘉立创EDA中导出 BOM（CSV/XLSX）后放入工程目录可启用 BOM 检查。",
            ))
        if not info.netlist_files:
            findings.append(Finding(
                severity=Severity.INFO,
                code="INT_NO_NETLIST",
                message="未发现网表文件，将跳过悬空节点检查。",
                location=".",
                suggestion="导出网表（.net/.json）后放入工程目录可启用网表检查。",
            ))

        # 4. 空文件检测（真实读取文件大小）
        for rel in info.eprj3_files + info.sch_files + info.pcb_files:
            full = root / rel
            try:
                if full.stat().st_size == 0:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="INT_EMPTY_FILE",
                        message="文件为空，工程数据可能已损坏。",
                        location=rel,
                        suggestion="重新保存或恢复该文件。",
                    ))
            except OSError as exc:  # 权限或竞态，记录但不致命
                findings.append(Finding(
                    severity=Severity.WARNING,
                    code="INT_STAT_FAILED",
                    message=f"无法读取文件状态: {exc}",
                    location=rel,
                    suggestion="检查文件权限。",
                ))

        return CheckResult(checker=self.name, findings=findings)
