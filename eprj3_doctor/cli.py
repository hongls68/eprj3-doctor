"""eprj3-doctor 命令行入口。

用法：
    python -m eprj3_doctor check <工程目录> [-f text|json] [-o 输出文件]
    python -m eprj3_doctor probe
    python -m eprj3_doctor selftest
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .checks import DEFAULT_CHECKERS
from .cli_bridge import detect_cli
from .models import Report
from .report import write_report
from .scanner import ProjectScanner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eprj3-doctor",
        description="嘉立创EDA .eprj3 工程体检助手 — 校验工程完整性、BOM 立创编号与网表悬空。",
    )
    parser.add_argument("--version", action="version", version=f"eprj3-doctor {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="对一个 .eprj3 工程执行体检")
    check.add_argument("path", help="工程根目录（包含 .eprj3 的文件夹工程）")
    check.add_argument("-f", "--format", choices=["text", "json"], default="text", help="报告格式")
    check.add_argument("-o", "--output", help="报告输出文件路径（不指定则打印到 stdout）")
    check.add_argument("--strict", action="store_true", help="存在 WARNING 也视为失败（退出码非 0）")

    sub.add_parser("probe", help="探测本机 lceda-pro CLI 是否可用")

    sub.add_parser("selftest", help="对内置示例工程自检，验证安装是否正确")
    return parser


def cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.path).expanduser()
    scanner = ProjectScanner()
    info = scanner.scan(root)

    report = Report(project_root=info.root)
    report.meta["cli"] = detect_cli().to_dict()
    for checker_cls in DEFAULT_CHECKERS:
        report.results.append(checker_cls().check(info, root))

    content = write_report(report, args.output, fmt=args.format)
    if not args.output:
        print(content)

    failed = not report.passed or (args.strict and report.warning_count > 0)
    return 1 if failed else 0


def cmd_probe(_args: argparse.Namespace) -> int:
    status = detect_cli()
    print(f"CLI available : {status.available}")
    print(f"executable    : {status.executable or '-'}")
    print(f"version       : {status.version or '-'}")
    print(f"note          : {status.note}")
    return 0 if status.available else 2


def cmd_selftest(_args: argparse.Namespace) -> int:
    """对内置 good 工程体检，期望通过；对 broken 工程体检，期望失败。"""
    here = Path(__file__).resolve().parent.parent
    fixtures = here / "tests" / "fixtures"
    scanner = ProjectScanner()

    def health(path: Path) -> tuple[bool, int]:
        info = scanner.scan(path)
        r = Report(project_root=info.root)
        for checker_cls in DEFAULT_CHECKERS:
            r.results.append(checker_cls().check(info, path))
        return r.passed, r.health_score

    good_ok, good_score = health(fixtures / "good_project")
    broken_ok, _ = health(fixtures / "broken_project")

    print(f"good_project  : passed={good_ok}, health={good_score} (期望 passed=True)")
    print(f"broken_project: passed={broken_ok} (期望 passed=False)")
    if good_ok and not broken_ok:
        print("SELFTEST OK")
        return 0
    print("SELFTEST FAILED")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "check":
        return cmd_check(args)
    if args.command == "probe":
        return cmd_probe(args)
    if args.command == "selftest":
        return cmd_selftest(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
