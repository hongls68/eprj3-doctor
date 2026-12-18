"""eprj3-doctor 命令行入口。

子命令：
    check   静态体检（不依赖 EDA）；--cli-export-dir 可追加一致性校验
    live    通过真实 lceda-pro CLI 从工程导出 BOM/网表/DRC 后体检
    probe   探测本机 lceda-pro CLI 是否可用
    selftest 对内置示例工程自检

用法示例：
    python -m eprj3_doctor check <工程目录> [-f text|json] [-o 文件]
    python -m eprj3_doctor check <工程目录> --cli-export-dir <导出目录>
    python -m eprj3_doctor live <工程.eprj3> [-o 导出目录] [-f text|json]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .checks import ConsistencyChecker, DEFAULT_CHECKERS
from .cli_bridge import CLIError, LCedaBridge
from .models import Report
from .report import write_report
from .scanner import ProjectScanner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eprj3-doctor",
        description="嘉立创EDA .eprj3 工程体检助手 — 完整性、BOM 立创编号、网表悬空与真实工程一致性校验。",
    )
    parser.add_argument("--version", action="version", version=f"eprj3-doctor {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="静态体检一个 .eprj3 工程（无需 EDA）")
    check.add_argument("path", help="工程根目录（包含 .eprj3 的文件夹工程）")
    check.add_argument("-f", "--format", choices=["text", "json"], default="text", help="报告格式")
    check.add_argument("-o", "--output", help="报告输出文件路径（不指定则打印到 stdout）")
    check.add_argument("--strict", action="store_true", help="存在 WARNING 也视为失败（退出码非 0）")
    check.add_argument("--cli-export-dir", help="CLI 导出目录；提供后追加真实工程一致性校验")

    live = sub.add_parser("live", help="用真实 lceda-pro CLI 从工程导出数据后体检")
    live.add_argument("eprj3", help="工程 .eprj3 文件路径")
    live.add_argument("-o", "--output-dir", help="CLI 导出产物目录（默认临时目录）")
    live.add_argument("-f", "--format", choices=["text", "json"], default="text")
    live.add_argument("--report-out", help="体检报告输出文件")
    live.add_argument("--strict", action="store_true")

    sub.add_parser("probe", help="探测本机 lceda-pro CLI 是否可用")
    sub.add_parser("selftest", help="对内置示例工程自检，验证安装是否正确")
    return parser


def _run_report(root: Path, extra_checkers: list | None = None,
                cli_status: dict | None = None) -> Report:
    scanner = ProjectScanner()
    info = scanner.scan(root)
    report = Report(project_root=info.root)
    if cli_status is not None:
        report.meta["cli"] = cli_status
    for checker_cls in DEFAULT_CHECKERS:
        report.results.append(checker_cls().check(info, root))
    for checker in (extra_checkers or []):
        report.results.append(checker.check(info, root))
    return report


def cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.path).expanduser()
    extra: list = []
    status = LCedaBridge.detect().to_dict()

    if args.cli_export_dir:
        export_dir = Path(args.cli_export_dir).expanduser()
        extra.append(ConsistencyChecker(export_dir))

    report = _run_report(root, extra_checkers=extra, cli_status=status)
    content = write_report(report, args.output, fmt=args.format)
    if not args.output:
        print(content)

    failed = not report.passed or (args.strict and report.warning_count > 0)
    return 1 if failed else 0


def cmd_live(args: argparse.Namespace) -> int:
    eprj3 = Path(args.eprj3).expanduser()
    if not eprj3.exists():
        print(f"错误：工程文件不存在: {eprj3}", file=sys.stderr)
        return 2

    status = LCedaBridge.detect()
    if not status.available:
        print(f"错误：未检测到 lceda-pro CLI。{status.note}", file=sys.stderr)
        return 2

    bridge = LCedaBridge()
    try:
        print("[1/3] 从真实工程导出 BOM/网表/DRC ...", file=sys.stderr)
        out = bridge.export_all(eprj3_path=eprj3, out_dir=args.output_dir)
        print(f"      导出目录: {Path(out['bom_path']).parent}", file=sys.stderr)
    except CLIError as exc:
        print(f"错误：CLI 导出失败: {exc}", file=sys.stderr)
        return 1

    # 工程根目录：.eprj3 所在目录
    root = eprj3.parent
    export_dir = Path(out["bom_path"]).parent
    report = _run_report(
        root,
        extra_checkers=[ConsistencyChecker(export_dir)],
        cli_status={**status.to_dict(), "export": {
            "bom": out["bom_path"], "netlist": out["netlist_path"], "drc": out["drc_path"],
        }},
    )
    content = write_report(report, args.report_out, fmt=args.format)
    if not args.report_out:
        print(content)

    failed = not report.passed or (args.strict and report.warning_count > 0)
    return 1 if failed else 0


def cmd_probe(_args: argparse.Namespace) -> int:
    status = LCedaBridge.detect()
    print(f"CLI available : {status.available}")
    print(f"executable    : {status.executable or '-'}")
    print(f"version       : {status.version or '-'}")
    print(f"note          : {status.note}")
    return 0 if status.available else 2


def cmd_selftest(_args: argparse.Namespace) -> int:
    here = Path(__file__).resolve().parent.parent
    fixtures = here / "tests" / "fixtures"

    def health(path: Path) -> tuple[bool, int]:
        report = _run_report(path)
        return report.passed, report.health_score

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
    if args.command == "live":
        return cmd_live(args)
    if args.command == "probe":
        return cmd_probe(args)
    if args.command == "selftest":
        return cmd_selftest(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
