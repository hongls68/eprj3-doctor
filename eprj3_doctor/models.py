"""eprj3-doctor 数据模型。

定义体检过程中流转的核心结构：问题严重级别、单条问题、工程信息、
检查结果与最终报告。所有结构都提供 to_dict() 以便序列化为 JSON。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# 常规位号格式：字母前缀 + 数字，可带后缀（如 R1、C23、U1A、LED12）
REF_TOKEN_PATTERN = re.compile(r"[A-Za-z]{1,4}\d{1,5}[A-Za-z]?")


class Severity(str, Enum):
    """问题严重级别。"""

    ERROR = "ERROR"      # 会导致生产/下单错误，必须修复
    WARNING = "WARNING"  # 可能影响质量，建议修复
    INFO = "INFO"        # 提示信息，不强制处理


@dataclass
class Finding:
    """单条体检问题。"""

    severity: Severity
    code: str                 # 稳定的问题代码，如 BOM_MISSING_LCSC
    message: str              # 人类可读描述
    location: str = ""        # 相关文件/位号位置
    suggestion: str = ""      # 修复建议

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "location": self.location,
            "suggestion": self.suggestion,
        }


@dataclass
class BOMItem:
    """BOM 中的一行器件记录。"""

    ref: str                  # 位号，如 R1、C2、U3
    name: str = ""            # 器件名称
    package: str = ""         # 封装
    lcsc: str = ""            # 立创编号（C 编号），如 C25804
    raw: dict[str, str] = field(default_factory=dict)  # 原始行，便于追溯

    @property
    def has_lcsc(self) -> bool:
        """是否填写了看起来合法的立创编号。"""
        return bool(re.fullmatch(r"C\d{3,10}", self.lcsc.strip(), re.IGNORECASE))

    @property
    def ref_tokens(self) -> list[str]:
        """把位号单元格拆成独立位号（兼容 'C1,C3,C15' 这类合并写法）。"""
        return [t for t in re.split(r"[,，;；、\s]+", self.ref.strip()) if t]

    @property
    def bad_ref_tokens(self) -> list[str]:
        """不符合常规位号格式（字母前缀+数字，可带后缀）的片段。"""
        return [t for t in self.ref_tokens if not REF_TOKEN_PATTERN.fullmatch(t)]


@dataclass
class NetNode:
    """网表中的一个网络节点。"""

    net_name: str
    pins: list[str] = field(default_factory=list)


@dataclass
class ProjectInfo:
    """扫描得到的工程结构信息。"""

    root: str
    eprj3_files: list[str] = field(default_factory=list)
    sch_files: list[str] = field(default_factory=list)
    pcb_files: list[str] = field(default_factory=list)
    bom_files: list[str] = field(default_factory=list)
    netlist_files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "eprj3_files": self.eprj3_files,
            "sch_files": self.sch_files,
            "pcb_files": self.pcb_files,
            "bom_files": self.bom_files,
            "netlist_files": self.netlist_files,
        }


@dataclass
class CheckResult:
    """单个检查器的执行结果。"""

    checker: str
    findings: list[Finding] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not any(f.severity == Severity.ERROR for f in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "checker": self.checker,
            "passed": self.passed,
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass
class Report:
    """一次体检的完整报告。"""

    project_root: str
    results: list[CheckResult] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def findings(self) -> list[Finding]:
        return [f for r in self.results for f in r.findings]

    def count(self, severity: Severity) -> int:
        return sum(1 for f in self.findings if f.severity == severity)

    @property
    def error_count(self) -> int:
        return self.count(Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return self.count(Severity.WARNING)

    @property
    def passed(self) -> bool:
        return self.error_count == 0

    @property
    def health_score(self) -> int:
        """健康分：满分 100，按问题加权扣分，下限 0。"""
        score = 100 - self.error_count * 15 - self.warning_count * 4 - self.count(Severity.INFO) * 1
        return max(0, score)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_root": self.project_root,
            "passed": self.passed,
            "health_score": self.health_score,
            "summary": {
                "errors": self.error_count,
                "warnings": self.warning_count,
                "infos": self.count(Severity.INFO),
            },
            "meta": self.meta,
            "results": [r.to_dict() for r in self.results],
        }
