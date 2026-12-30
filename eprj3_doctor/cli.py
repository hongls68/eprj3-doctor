"""eprj3-doctor 命令行入口。

子命令：
    check       静态体检（不依赖 EDA）；--cli-export-dir 可追加一致性校验
    live        通过真实 lceda-pro CLI 从工程导出 BOM/网表/DRC 后体检
                （前置检查登录/加载状态，未登录时退出码 3 并给指引）
    loginstate  探测编辑器登录/工程加载状态（live 的前置条件）
    ai          用大模型解读体检报告（可选增强，支持 DeepSeek/通义等）
    draw        AI 真实画电路：自然语言需求 → 结构化电路 JSON → 本地确定性校验
                → 写入真实 .eprj3 工程（嘉立创EDA 源数据 API）并做磁盘/网表核对
    probe       探测本机 lceda-pro CLI 是否可用
    selftest    对内置示例工程自检

用法示例：
    python -m eprj3_doctor check <工程目录> [-f text|json] [-o 文件]
    python -m eprj3_doctor check <工程目录> --cli-export-dir <导出目录>
    python -m eprj3_doctor live <工程.eprj3> [-o 导出目录] [-f text|json]
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
from pathlib import Path

from . import __version__
from .checks import DEFAULT_CHECKERS, ConsistencyChecker
from .cli_bridge import CLIError, LCedaBridge
from .models import Report
from .report import write_report
from .scanner import ProjectScanner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="eprj3-doctor",
        description=(
            "嘉立创EDA .eprj3 工程体检助手 — 完整性、BOM 立创编号、"
            "网表悬空与真实工程一致性校验。"
        ),
    )
    parser.add_argument("--version", action="version", version=f"eprj3-doctor {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="静态体检一个 .eprj3 工程（无需 EDA）")
    check.add_argument("path", help="工程根目录（包含 .eprj3 的文件夹工程）")
    check.add_argument("-f", "--format", choices=["text", "json"], default="text", help="报告格式")
    check.add_argument("-o", "--output", help="报告输出文件路径（不指定则打印到 stdout）")
    check.add_argument(
        "--strict", action="store_true", help="存在 WARNING 也视为失败（退出码非 0）",
    )
    check.add_argument("--cli-export-dir", help="CLI 导出目录；提供后追加真实工程一致性校验")

    live = sub.add_parser("live", help="用真实 lceda-pro CLI 从工程导出数据后体检")
    live.add_argument("eprj3", help="工程 .eprj3 文件路径")
    live.add_argument("-o", "--output-dir", help="CLI 导出产物目录（默认临时目录）")
    live.add_argument("-f", "--format", choices=["text", "json"], default="text")
    live.add_argument("--report-out", help="体检报告输出文件")
    live.add_argument("--strict", action="store_true")
    live.add_argument("--wait-login", type=int, default=0, metavar="秒",
                      help="编辑器未加载工程时等待登录的最长秒数（每 3 秒轮询）")

    loginstate = sub.add_parser(
        "loginstate",
        help="探测嘉立创EDA客户端登录/工程加载状态（live 命令的前置条件）")
    loginstate.add_argument("eprj3", nargs="?",
                            help="可选 .eprj3 工程路径；提供时打开该工程探测")
    loginstate.add_argument("--wait", type=int, default=0, metavar="秒",
                            help="等待登录的最长秒数（每 3 秒轮询）")

    ai = sub.add_parser("ai", help="用大模型解读体检报告（可选增强）")
    ai.add_argument("path", help="工程根目录")
    ai.add_argument("--provider", default="deepseek",
                    help="厂商: deepseek/qwen/kimi/glm/doubao，或 all（遍历所有已配置 key 的厂商）")
    ai.add_argument("--api-key", help="API key（也可设对应环境变量，如 DEEPSEEK_API_KEY）")
    ai.add_argument("--model", help="覆盖默认模型名")
    ai.add_argument("--out", help="把验证结果（JSON，不含 key）写入文件")
    ai.add_argument("--timeout", type=int, default=60)

    draw = sub.add_parser(
        "draw", help="AI 真实画电路：需求 → 结构化电路 JSON → 本地校验 → 写入 .eprj3 工程")
    draw.add_argument("request", nargs="?", default="", help="自然语言电路需求")
    draw.add_argument("--provider", default="deepseek",
                      help="厂商: deepseek/qwen/kimi/glm/doubao（默认 deepseek）")
    draw.add_argument("--api-key", help="API key（也可设对应环境变量，如 DEEPSEEK_API_KEY）")
    draw.add_argument("--model", help="覆盖默认模型名")
    draw.add_argument("--project", help="生成工程复制到此目录（默认留在 EDA 工程根目录）")
    draw.add_argument(
        "--name", help="工程名（字母/数字/中划线；默认按 --project 目录名或时间生成）"
    )
    draw.add_argument("--dry-run", action="store_true", help="只生成并校验 JSON，不写入 EDA")
    draw.add_argument("--out", help="把验证记录（JSON，不含 key）写入文件")
    draw.add_argument("--force", action="store_true", help="--project 目录非空时覆盖")
    draw.add_argument("--timeout", type=int, default=90, help="模型请求超时（秒）")
    draw.add_argument("--catalog", action="store_true", help="打印已验证的立创器件目录后退出")

    sub.add_parser("probe", help="探测本机 lceda-pro CLI 是否可用")
    sub.add_parser("selftest", help="对内置示例工程自检，验证安装是否正确")
    ui = sub.add_parser("webui", help="启动本地可视化 AI 电路工作台（浏览器）")
    ui.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    ui.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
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

    try:
        report = _run_report(root, extra_checkers=extra, cli_status=status)
    except FileNotFoundError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    except NotADirectoryError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    try:
        content = write_report(report, args.output, fmt=args.format)
    except OSError as exc:
        print(f"错误：报告写入失败: {exc}", file=sys.stderr)
        return 2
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

    # 前置检查：未登录时编辑器不加载工程，导出必然为空——快速失败并给指引
    print("[0/3] 探测登录/工程加载状态 ...", file=sys.stderr)
    try:
        state = bridge.preflight(eprj3_path=eprj3, wait_seconds=args.wait_login)
    except CLIError as exc:
        print(f"错误：状态预检失败: {exc}", file=sys.stderr)
        return 2
    if not state.get("loaded"):
        print("错误：EDA 编辑器未加载 workspace/工程。", file=sys.stderr)
        print("      典型原因：客户端处于\"完全离线模式\"（Full Offline）。", file=sys.stderr)
        print("      处理：设置(I) → 运行模式 切为半离线/在线后重试；", file=sys.stderr)
        print("            或加 --wait-login 120 在命令等待期间完成切换。", file=sys.stderr)
        print("            状态诊断可单独运行: "
              "python -m eprj3_doctor loginstate <工程.eprj3>", file=sys.stderr)
        return 3
    if not state.get("loggedIn"):
        print("[i] 当前未登录嘉立创账号（占位账号 LCSC）。", file=sys.stderr)
        print("    半离线模式下本地导出 BOM/网表/DRC 不受影响；"
              "在线协作/下单需登录。", file=sys.stderr)

    try:
        print("[1/3] 从真实工程导出 BOM/网表/DRC ...", file=sys.stderr)
        out = bridge.export_all(eprj3_path=eprj3, out_dir=args.output_dir)
        print(f"      导出目录: {Path(out['bom_path']).parent}", file=sys.stderr)
    except CLIError as exc:
        print(f"错误：CLI 导出失败: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"错误：导出文件落盘失败: {exc}", file=sys.stderr)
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


def cmd_loginstate(args: argparse.Namespace) -> int:
    status = LCedaBridge.detect()
    if not status.available:
        print(f"错误：未检测到 lceda-pro CLI。{status.note}", file=sys.stderr)
        return 2

    bridge = LCedaBridge()
    eprj3 = Path(args.eprj3).expanduser() if args.eprj3 else None
    if eprj3 is not None and not eprj3.exists():
        print(f"错误：工程文件不存在: {eprj3}", file=sys.stderr)
        return 2

    try:
        state = bridge.preflight(eprj3_path=eprj3, wait_seconds=args.wait)
    except CLIError as exc:
        print(f"错误：状态探测失败: {exc}", file=sys.stderr)
        return 2

    mode = str(state.get("mode") or "")
    mode_label = {
        "online": "在线", "half_offline": "半离线", "offline": "完全离线",
    }.get(mode, mode or "未知")
    print(f"运行模式   : {mode_label}")
    if state.get("loggedIn"):
        account = "已登录: " + str(state.get("username"))
    else:
        account = "未登录（占位账号 LCSC）"
    print(f"账号状态   : {account}")
    print(f"工程加载   : {'是' if state.get('loaded') else '否'}")
    project = state.get("projectName") or ("已加载" if state.get("hasProject") else "未加载")
    print(f"当前工程   : {project}")
    print(f"工作区     : {'已加载' if state.get('hasWorkspace') else '未加载'}")
    if args.wait:
        print(f"等待耗时   : {state.get('waitedSeconds', 0)}s")
    if state.get("loaded"):
        note = "" if state.get("loggedIn") else "（半离线模式下未登录也可本地导出 BOM/网表/DRC）"
        print(f"结论       : 编辑器已就绪，可以直接运行 live 命令导出真实数据{note}。")
        return 0
    print("结论       : 编辑器未加载工程——典型原因是**完全离线模式**（Full Offline）。")
    print("             处理：客户端 设置(I) → 运行模式 切为半离线/在线后重试；")
    print("                   或加 --wait 120 在命令等待期间完成切换。")
    return 3


def cmd_ai(args: argparse.Namespace) -> int:
    from .ai_explain import PROVIDERS, AIExplainError, build_validation_record, explain

    root = Path(args.path).expanduser()
    report = _run_report(root)
    if args.provider == "all":
        targets = [p for p, preset in PROVIDERS.items()
                   if args.api_key or os.environ.get(preset["env"])]
        if not targets:
            print("错误：未配置任何厂商的 API key。", file=sys.stderr)
            return 2
    else:
        targets = [args.provider]

    results = []
    for name in targets:
        try:
            res = explain(report, provider=name, api_key=args.api_key,
                          model=args.model, timeout=args.timeout)
            results.append(res.to_dict())
            print(f"=== {res.vendor} ({res.model}) ===")
            print(res.explanation)
            print(
                f"[耗时 {res.elapsed_seconds:.2f}s, "
                f"tokens {res.prompt_tokens}/{res.completion_tokens}]"
            )
        except AIExplainError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            if not results:
                return 1
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        # 复现命令不含 --api-key，绝不把凭据写进验证记录
        cmd_parts = ["python -m eprj3_doctor ai", str(args.path),
                     "--provider", args.provider]
        if args.model:
            cmd_parts += ["--model", args.model]
        record = build_validation_record(report, results, " ".join(cmd_parts))
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(record, fh, ensure_ascii=False, indent=2)
        print(f"验证记录已写入: {args.out}")
    return 0 if results else 1


def _write_json_file(path: str, data: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def _check_generated_project(output_dir: Path) -> dict:
    """对生成的工程跑一次体检，返回 {passed, health_score, errors, warnings}。"""
    try:
        report = _run_report(output_dir)
    except (FileNotFoundError, NotADirectoryError, OSError) as exc:
        return {"passed": False, "health_score": 0, "errors": [str(exc)], "warnings": []}
    return {
        "passed": report.passed,
        "health_score": report.health_score,
        "errors": [{"code": f.code, "message": f.message}
                   for f in report.findings if f.severity.value == "ERROR"],
        "warnings": [{"code": f.code, "message": f.message}
                     for f in report.findings if f.severity.value == "WARNING"],
    }


def cmd_draw(args: argparse.Namespace) -> int:
    from .draw import (
        DrawError,
        build_draw_record,
        catalog_prompt_lines,
        generate_and_validate,
        write_to_eda,
    )

    if args.catalog:
        print("\n".join(catalog_prompt_lines()))
        return 0

    if not str(args.request).strip():
        print(
            "错误：请给出电路需求，例如："
            "python -m eprj3_doctor draw \"5V 转 3.3V 电源指示灯，限流电阻 1k\" "
            "--provider deepseek",
            file=sys.stderr,
        )
        return 2

    # 复现命令不含 --api-key，绝不把凭据写进验证记录
    cmd_parts = ["python -m eprj3_doctor draw", json.dumps(args.request, ensure_ascii=False),
                 "--provider", args.provider]
    if args.model:
        cmd_parts += ["--model", args.model]
    if args.project:
        cmd_parts += ["--project", args.project]
    if args.name:
        cmd_parts += ["--name", args.name]
    if args.dry_run:
        cmd_parts += ["--dry-run"]
    run_command = " ".join(cmd_parts)

    print(f"[1/3] 调用 {args.provider} 生成结构化电路 JSON ...", file=sys.stderr)
    try:
        outcome = generate_and_validate(
            args.request, provider=args.provider, api_key=args.api_key,
            model=args.model, timeout=args.timeout)
    except DrawError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        if args.out:
            _write_json_file(args.out, build_draw_record(None, run_command, error=str(exc)))
        return 1

    validation = outcome.validation
    print(f"      厂商 {outcome.vendor} / 模型 {outcome.model}"
          f"{'（响应 model=' + outcome.api_model + '）' if outcome.api_model else ''}"
          f"，耗时 {outcome.elapsed_seconds:.2f}s，"
          f"tokens {outcome.prompt_tokens}/{outcome.completion_tokens}", file=sys.stderr)

    print("[2/3] 本地确定性校验 ...", file=sys.stderr)
    if validation.layout is not None:
        print(f"      通过：{validation.summary['components']} 个器件、"
              f"{validation.summary['nets']} 个网络、"
              f"{validation.summary['connected_pins']} 个已连引脚、"
              f"{validation.summary['wires']} 条引脚引线", file=sys.stderr)
    else:
        print(f"      未通过：{len(validation.errors)} 个错误、{len(validation.warnings)} 个警告",
              file=sys.stderr)
        for e in validation.errors[:10]:
            print(f"        - [{e.code}] {e.message}" + (f" @ {e.where}" if e.where else ""),
                  file=sys.stderr)
        if args.out:
            _write_json_file(args.out, build_draw_record(
                outcome, run_command, dry_run=args.dry_run))
        return 1

    for w in validation.warnings[:10]:
        print(f"      ! [{w.code}] {w.message}", file=sys.stderr)

    if args.dry_run:
        print("[3/3] --dry-run：仅输出校验结果与布局（未写入 EDA）", file=sys.stderr)
        if validation.circuit is not None:
            print(json.dumps(validation.circuit, ensure_ascii=False, indent=2))
        if args.out:
            _write_json_file(args.out, build_draw_record(
                outcome, run_command, dry_run=True))
        return 0

    status = LCedaBridge.detect()
    if not status.available:
        print(f"错误：未检测到 lceda-pro CLI。{status.note}", file=sys.stderr)
        if args.out:
            _write_json_file(args.out, build_draw_record(
                outcome, run_command, error="lceda-pro CLI 不可用"))
        return 2

    # 工程名：显式 --name > --project 目录名 > 按时间生成；只允许字母/数字/中划线
    raw_name = args.name or (
        Path(args.project).expanduser().name if args.project else
        "ai-draw-" + time.strftime("%Y%m%d-%H%M%S"))
    name = "".join(ch if (ch.isascii() and (ch.isalnum() or ch == "-")) else "-" for ch in raw_name)
    name = name.strip("-") or ("ai-draw-" + time.strftime("%Y%m%d-%H%M%S"))

    print(f"[3/3] 写入嘉立创EDA：新建工程 {name} → 源数据写入 → 等落盘 → 网表核对 ...",
          file=sys.stderr)
    try:
        bridge = LCedaBridge()
        eda = write_to_eda(
            name, validation.layout, description=args.request[:180],
            target_dir=args.project, force=args.force,
            bridge=bridge, log=lambda m: print(f"      {m}", file=sys.stderr))
    except DrawError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        if args.out:
            _write_json_file(args.out, build_draw_record(
                outcome, run_command, error=str(exc)))
        return 1

    for err in eda.get("errors", []):
        print(f"      错误：{err}", file=sys.stderr)

    check: dict | None = None
    out_dir = eda.get("output_dir")
    if out_dir and Path(out_dir).is_dir():
        check = _check_generated_project(Path(out_dir))
        print(f"      eprj3-doctor check: passed={check['passed']}, "
              f"health={check['health_score']}/100, errors={len(check['errors'])}, "
              f"warnings={len(check['warnings'])}", file=sys.stderr)

    disk = (eda.get("steps") or {}).get("disk") or {}
    net = (eda.get("steps") or {}).get("netlist") or {}
    print(f"      工程目录: {out_dir}")
    print(f"      落盘: 器件 {disk.get('components')} 个 {disk.get('designators')}，"
          f"导线 {disk.get('wires')} 条，网络标签 {disk.get('net_attrs')} 个 {disk.get('nets')}")
    print(f"      网表核对: checked={net.get('checked')}，"
          f"不一致引脚 {len(net.get('mismatches') or [])} 个")

    if args.out:
        _write_json_file(args.out, build_draw_record(
            outcome, run_command, eda=eda, check=check))
        print(f"验证记录已写入: {args.out}", file=sys.stderr)

    ok = bool(eda.get("ok") and (check is None or check.get("passed")))
    print(f"结论: {'通过' if ok else '未通过'}"
          f"（AI 生成的原理图仍需在嘉立创EDA中人工核对网表后再下单）",
          file=sys.stderr)
    return 0 if ok else 1


def cmd_probe(_args: argparse.Namespace) -> int:
    status = LCedaBridge.detect()
    print(f"CLI available : {status.available}")
    print(f"executable    : {status.executable or '-'}")
    print(f"version       : {status.version or '-'}")
    print(f"note          : {status.note}")
    return 0 if status.available else 2


def cmd_selftest(_args: argparse.Namespace) -> int:
    # 优先用包内自带示例（pip 安装后也能跑）；仓库开发模式回退 tests/fixtures
    pkg_samples = Path(__file__).resolve().parent / "samples"
    if (pkg_samples / "good_project").is_dir():
        fixtures = pkg_samples
    else:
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


def _harden_stdio() -> None:
    """控制台输出编码加固（CI Windows 矩阵实测复现的真实崩溃，Bug #14）。

    Windows 控制台代码页为 cp1252（西文系统/英文 CI runner）等无法表示
    中文字符的编码时，print() 中文会抛 UnicodeEncodeError 使工具崩溃。
    处理方式：保留控制台原编码，仅把错误策略改为 replace——
    中文 Windows（GBK/cp936）能完整编码中文，行为不变；
    无法编码的环境把不可表示字符降级为 '?'，绝不崩溃。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue  # StringIO 等包装流不支持 reconfigure
        # 已关闭/特殊流可能抛 ValueError/OSError：忽略，绝不因输出加固崩溃
        with contextlib.suppress(ValueError, OSError):
            reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _harden_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "check":
        return cmd_check(args)
    if args.command == "live":
        return cmd_live(args)
    if args.command == "loginstate":
        return cmd_loginstate(args)
    if args.command == "ai":
        return cmd_ai(args)
    if args.command == "draw":
        return cmd_draw(args)
    if args.command == "probe":
        return cmd_probe(args)
    if args.command == "selftest":
        return cmd_selftest(args)
    if args.command == "webui":
        from .webui import main as webui_main
        return webui_main(["--port", str(args.port), "--host", args.host])
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
