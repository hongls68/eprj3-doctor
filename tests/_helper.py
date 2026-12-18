"""测试辅助函数：构造 Report。"""
from pathlib import Path

from eprj3_doctor.checks import DEFAULT_CHECKERS
from eprj3_doctor.models import Report
from eprj3_doctor.scanner import ProjectScanner

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def scan_and_check(path: Path) -> Report:
    """扫描并对工程执行全部检查，返回 Report。"""
    info = ProjectScanner().scan(path)
    report = Report(project_root=info.root)
    for checker_cls in DEFAULT_CHECKERS:
        report.results.append(checker_cls().check(info, path))
    return report


def codes(report: Report) -> set[str]:
    """提取报告中所有问题代码，便于断言。"""
    return {f.code for f in report.findings}
