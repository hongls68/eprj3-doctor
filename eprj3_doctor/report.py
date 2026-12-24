"""报告生成：把体检结果渲染为文本或 JSON。

文本报告面向人阅读，JSON 报告面向 CI/脚本消费。两者内容一致。
"""
from __future__ import annotations

import json
from pathlib import Path

from .models import Report, Severity

_SEVERITY_MARK = {
    Severity.ERROR: "✗",
    Severity.WARNING: "!",
    Severity.INFO: "i",
}


def render_text(report: Report) -> str:
    """渲染人类可读的文本报告（UTF-8）。"""
    lines: list[str] = []
    lines.append("=" * 64)
    lines.append("eprj3-doctor 工程体检报告")
    lines.append("=" * 64)
    lines.append(f"工程目录  : {report.project_root}")
    lines.append(f"体检结论  : {'通过 ✓' if report.passed else '未通过 ✗'}")
    lines.append(f"健康分    : {report.health_score}/100")
    lines.append(
        f"问题统计  : ERROR={report.error_count}  "
        f"WARNING={report.warning_count}  INFO={report.count(Severity.INFO)}"
    )
    if report.meta:
        lines.append(f"元信息    : {json.dumps(report.meta, ensure_ascii=False)}")
    lines.append("-" * 64)

    any_finding = False
    for result in report.results:
        for f in result.findings:
            any_finding = True
            mark = _SEVERITY_MARK.get(f.severity, "?")
            loc = f" [{f.location}]" if f.location else ""
            lines.append(f"{mark} [{result.checker.upper()}] {f.code}{loc}")
            lines.append(f"    {f.message}")
            if f.suggestion:
                lines.append(f"    → 建议: {f.suggestion}")

    if not any_finding:
        lines.append("未发现任何问题，工程体检通过。")
    lines.append("=" * 64)
    return "\n".join(lines)


def render_json(report: Report, indent: int = 2) -> str:
    """渲染 JSON 报告。"""
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=indent)


def write_report(report: Report, output: str | Path | None, fmt: str = "text") -> str:
    """生成报告内容，可选写入文件。返回报告字符串。"""
    content = render_json(report) if fmt == "json" else render_text(report)
    if output:
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return content
