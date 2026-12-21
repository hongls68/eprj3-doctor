"""lceda-pro CLI 桥接：按官方文档实现完整调用链。

嘉立创EDA专业版 CLI 的权威契约（见 prodocs cli-for-ai.md）：
  - doctor / open / session 是顶层子命令；
  - 网表、BOM、DRC 没有顶层 export 命令，必须通过
    ``invoke --session <id> --code-file <js>`` 在编辑器内执行 eda.* API；
  - 所有命令返回统一 JSON envelope::{ok, value, logs, durationMs}；
    invoke 的 ok:true 只代表 JS 跑起来，业务成功还要看 value；
  - 脚本自己 open 的 session，结束要用 session close --destroy 关掉。

设计原则：
  1. 只读探测，不修改用户工程文件（导出文件写到独立的 out 目录）；
  2. CLI 不可用时优雅降级，不阻断静态体检；
  3. 所有子进程带超时；session 用 contextmanager 保证异常时也关闭；
  4. 命令名可通过参数注入，便于用 mock CLI 在无 EDA 环境验证。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator


class CLIError(RuntimeError):
    """CLI 调用或业务校验失败。"""


@dataclass
class CLIStatus:
    """CLI 可用性探测结果。"""

    available: bool
    executable: str = ""
    version: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "executable": self.executable,
            "version": self.version,
            "note": self.note,
        }


@dataclass
class InvokeResult:
    """一次 invoke 的解析结果。"""

    ok: bool
    value: Any
    error: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def business_ok(self) -> bool:
        """invoke 的业务成功判定：顶层 ok 且无 error。"""
        return self.ok and not self.error


# JS 模板：与官方文档示例一一对应，路径/名称用 json 转义注入，避免注入问题
_JS_DRC = """\
// 由 eprj3-doctor 生成：原理图 DRC 检查
await eda.sch_Document.save();
await eda.sch_Document.waitForAllDocsConsistent();
const verbose = await eda.sch_Drc.check(true, false, true);
const passed = await eda.sch_Drc.check(true, false, false);
return {
  passed: passed,
  violationCount: verbose.length,
  violations: verbose.map(function(v){ return {rule: v.rule, type: v.type}; })
};
"""

_JS_BOM = """\
// 由 eprj3-doctor 生成：导出 BOM CSV 文本（回传，不落盘到工程）
// 等待画布一致，避免读到未重建的旧数据；空工程返回 undefined 时优雅返回
await eda.sch_Document.waitForAllDocsConsistent();
let bom;
try {{
  bom = await eda.sch_ManufactureData.getBomFile({name}, 'csv');
}} catch (e) {{
  return {{ bomText: '', size: 0, error: String(e) }};
}}
if (!bom) return {{ bomText: '', size: 0, error: 'empty project: getBomFile returned undefined' }};
const text = await bom.text();
return {{ bomText: text, size: bom.size }};
"""

# 实测 API（4.1.128 原型链探测确认存在）：
#   eda.dmt_Project.getReadyState / getCurrentProjectInfo
#   eda.dmt_Workspace.getCurrentWorkspaceInfo
# 未登录嘉立创账号时编辑器不加载任何 workspace/工程，三者均为空对象。
_JS_STATE = """\
// 由 eprj3-doctor 生成：探测编辑器登录/工程加载状态
const isEmpty = function(o){ return !o || typeof o !== 'object' || Object.keys(o).length === 0; };
let ready = null, proj = null, ws = null;
try { ready = eda.dmt_Project.getReadyState(); } catch (e) {}
try { proj = eda.dmt_Project.getCurrentProjectInfo(); } catch (e) {}
try { ws = eda.dmt_Workspace.getCurrentWorkspaceInfo(); } catch (e) {}
return {
  ready: ready || null,
  hasProject: !isEmpty(proj),
  hasWorkspace: !isEmpty(ws),
  loaded: !isEmpty(proj) || !isEmpty(ws)
};
"""

_JS_NETLIST = """\
// 由 eprj3-doctor 生成：导出 Protel2 网表文本
await eda.sch_Document.waitForAllDocsConsistent();
let f;
try {{
  f = await eda.sch_ManufactureData.getNetlistFile({name}, 'Protel2');
}} catch (e) {{
  return {{ netText: '', name: '', size: 0, error: String(e) }};
}}
if (!f) return {{ netText: '', name: '', size: 0, error: 'empty project: getNetlistFile returned undefined' }};
const txt = await f.text();
return {{ netText: txt, name: f.name, size: f.size }};
"""


class LCedaBridge:
    """封装 lceda-pro CLI 的会话与 invoke 调用。

    国内发行版可执行文件叫 ``lceda-pro``，国际/通用发行版叫 ``easyeda-pro``，
    二者 CLI 契约一致。resolve_executable() 会依次尝试这些名字及常见安装目录。

    Args:
        executable: CLI 可执行文件名或绝对路径。默认自动解析。
        timeout: 单个子进程超时（秒）。
    """

    # PATH 中的候选命令名
    CANDIDATE_NAMES = ("lceda-pro", "easyeda-pro")
    # Windows 下 winget / Inno 安装的常见绝对路径
    EXTRA_PATHS = (
        r"C:\Users\{user}\AppData\Local\Programs\easyeda-pro\easyeda-pro.exe",
        r"C:\Users\{user}\AppData\Local\Programs\lceda-pro\lceda-pro.exe",
    )

    def __init__(self, executable: str | list[str] | None = None, timeout: int = 120) -> None:
        # 允许传命令列表（如 [sys.executable, mock_script.py]），便于用 mock CLI 验证调用链
        self.executable = executable or self.resolve_executable() or "lceda-pro"
        self.timeout = timeout

    def _cmd(self, args: list[str]) -> list[str]:
        base = self.executable if isinstance(self.executable, list) else [self.executable]
        return [*base, *args]

    # ---------- 解析 ----------
    @staticmethod
    def resolve_executable() -> str | None:
        """在 PATH 和常见安装目录中解析 CLI 可执行文件。"""
        for name in LCedaBridge.CANDIDATE_NAMES:
            found = shutil.which(name)
            if found:
                return found
        # 查常见安装目录（展开 {user}）
        import os
        user = os.environ.get("USERNAME", "") or os.environ.get("USER", "")
        for tmpl in LCedaBridge.EXTRA_PATHS:
            path = tmpl.format(user=user)
            if os.path.isfile(path):
                return path
        return None

    # ---------- 探测 ----------
    @classmethod
    def detect(cls, name: str | None = None, timeout: int = 15) -> CLIStatus:
        exe = cls.resolve_executable() if name is None else shutil.which(name)
        if not exe:
            return CLIStatus(
                available=False,
                note="未在 PATH 或常见安装目录中找到 lceda-pro/easyeda-pro。安装嘉立创EDA专业版桌面客户端 v4.1.70+ 后可启用真实工程导出。",
            )
        status = CLIStatus(available=True, executable=exe)
        probe = cls(exe, timeout=timeout)
        try:
            env = probe.doctor()
            value = env.get("value", {}) or {}
            status.version = str(value.get("bridgeVersion") or value.get("version") or "")
            connected = value.get("connected")
            status.note = (
                f"CLI 可用；bridge 已连接={connected}。"
                if connected else
                "CLI 可用；当前无运行中的 editor，invoke 前需 open 会话。"
            )
        except CLIError as exc:
            status.note = f"找到可执行文件，但 doctor 探测失败: {exc}"
        return status

    # ---------- 底层执行 ----------
    def _run(self, args: list[str]) -> dict[str, Any]:
        cmd = self._cmd(args)
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=self.timeout,
                encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            raise CLIError(f"命令超时（{self.timeout}s）: {' '.join(args)}") from exc
        except OSError as exc:
            raise CLIError(f"无法执行 CLI: {exc}") from exc

        out = (proc.stdout or "").strip()
        if not out:
            raise CLIError(
                f"命令无 JSON 输出（returncode={proc.returncode}）: "
                f"{(proc.stderr or '').strip()[:200]}"
            )
        try:
            env = json.loads(out)
        except json.JSONDecodeError as exc:
            raise CLIError(f"CLI 输出不是合法 JSON: {out[:200]}") from exc
        if not isinstance(env, dict):
            raise CLIError(f"CLI 输出不是 JSON 对象: {type(env).__name__}")
        return env

    # ---------- 顶层子命令 ----------
    def doctor(self) -> dict[str, Any]:
        env = self._run(["doctor"])
        if not env.get("ok"):
            err = env.get("error", {})
            raise CLIError(f"doctor 失败: {err.get('message', env)}")
        return env

    def open_project(self, eprj3_path: str | os.PathLike[str] | None = None,
                     headless: bool = True) -> str:
        """打开会话，返回 sessionId。路径用正斜杠，避免 Windows 反斜杠问题。"""
        args = ["open"]
        if eprj3_path is not None:
            normalized = str(eprj3_path).replace("\\", "/")
            args += ["--path", normalized]
        if headless:
            args += ["--headless", "true"]
        env = self._run(args)
        if not env.get("ok"):
            raise CLIError(f"open 失败: {env.get('error', env)}")
        value = env.get("value") or {}
        sid = value.get("sessionId")
        if not sid:
            raise CLIError(f"open 成功但未返回 sessionId: {value}")
        return str(sid)

    def list_sessions(self) -> list[dict[str, Any]]:
        env = self._run(["session", "list"])
        if not env.get("ok"):
            raise CLIError(f"session list 失败: {env.get('error', env)}")
        value = env.get("value") or []
        return value if isinstance(value, list) else []

    def close_session(self, session_id: str) -> bool:
        env = self._run(["session", "close", "--session", session_id, "--destroy"])
        return bool(env.get("ok"))

    @contextmanager
    def session(self, eprj3_path: str | os.PathLike[str] | None = None,
                headless: bool = True) -> Iterator[str]:
        """上下文管理器：进入时 open，退出时确保 close --destroy。"""
        sid = self.open_project(eprj3_path, headless=headless)
        try:
            yield sid
        finally:
            try:
                self.close_session(sid)
            except CLIError:
                pass  # 关闭失败不掩盖主体异常

    # ---------- invoke ----------
    def invoke_code(self, session_id: str, code: str,
                    args: dict[str, Any] | None = None,
                    timeout_ms: int | None = None) -> InvokeResult:
        """用 --code 执行短脚本。长脚本请用 invoke_file。"""
        cmd_args = ["invoke", "--session", session_id, "--code", code]
        if args is not None:
            cmd_args += ["--args", json.dumps(args, ensure_ascii=False)]
        if timeout_ms is not None:
            cmd_args += ["--timeout", str(timeout_ms)]
        env = self._run(cmd_args)
        return self._parse_invoke(env)

    def invoke_file(self, session_id: str, code: str,
                    args: dict[str, Any] | None = None,
                    timeout_ms: int | None = None) -> InvokeResult:
        """用 --code-file - 从 stdin 传 JS，规避 Windows 32KB 命令行限制。"""
        cmd = self._cmd(["invoke", "--session", session_id, "--code-file", "-"])
        if args is not None:
            cmd += ["--args", json.dumps(args, ensure_ascii=False)]
        if timeout_ms is not None:
            cmd += ["--timeout", str(timeout_ms)]
        try:
            proc = subprocess.run(
                cmd, input=code, capture_output=True, text=True, timeout=self.timeout,
                encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            raise CLIError(f"invoke 超时（{self.timeout}s）") from exc
        except OSError as exc:
            raise CLIError(f"无法执行 CLI: {exc}") from exc
        out = (proc.stdout or "").strip()
        if not out:
            raise CLIError(f"invoke 无输出: {(proc.stderr or '').strip()[:200]}")
        try:
            env = json.loads(out)
        except json.JSONDecodeError as exc:
            raise CLIError(f"invoke 输出非 JSON: {out[:200]}") from exc
        return self._parse_invoke(env)

    @staticmethod
    def _parse_invoke(env: dict[str, Any]) -> InvokeResult:
        ok = bool(env.get("ok"))
        error = env.get("error") or {}
        value = env.get("value")
        return InvokeResult(ok=ok, value=value, error=error, raw=env)

    # ---------- 高层：三个真实导出 ----------
    def export_bom(self, session_id: str, bom_name: str = "BOM") -> str:
        """导出 BOM CSV 文本。业务失败（ok:true 但 value 缺失）会抛错。"""
        code = _JS_BOM.format(name=json.dumps(bom_name))
        result = self.invoke_file(session_id, code)
        if not result.business_ok:
            raise CLIError(f"导出 BOM 失败: {result.error or result.raw}")
        value = result.value or {}
        text = value.get("bomText")
        if not isinstance(text, str):
            raise CLIError(f"导出 BOM 业务成功但无 bomText: {value}")
        return text

    def export_netlist(self, session_id: str, net_name: str = "NET") -> str:
        code = _JS_NETLIST.format(name=json.dumps(net_name))
        result = self.invoke_file(session_id, code)
        if not result.business_ok:
            raise CLIError(f"导出网表失败: {result.error or result.raw}")
        value = result.value or {}
        text = value.get("netText")
        if not isinstance(text, str):
            raise CLIError(f"导出网表业务成功但无 netText: {value}")
        return text

    def check_drc(self, session_id: str) -> dict[str, Any]:
        result = self.invoke_file(session_id, _JS_DRC)
        if not result.business_ok:
            raise CLIError(f"DRC 检查失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"DRC 业务成功但 value 非对象: {value}")
        return value

    # ---------- 高层：登录/加载状态预检 ----------
    def check_state(self, session_id: str) -> dict[str, Any]:
        """探测会话中编辑器的工程加载状态。

        返回 {ready, hasProject, hasWorkspace, loaded}。
        ``loaded=False`` 通常意味着**未登录嘉立创账号**——此时编辑器
        不加载 workspace/工程，BOM/网表导出必然为空。
        """
        result = self.invoke_file(session_id, _JS_STATE)
        if not result.business_ok:
            raise CLIError(f"状态探测失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"状态探测 value 非对象: {value}")
        return value

    def preflight(self, eprj3_path: str | os.PathLike[str] | None = None,
                  wait_seconds: int = 0,
                  headless: bool = True) -> dict[str, Any]:
        """打开会话探测登录/加载状态；``wait_seconds>0`` 时每 3 秒轮询等待。

        用于 ``live`` 命令的前置检查：未登录时快速失败并给出明确指引，
        而不是导出一堆空文件。
        """
        with self.session(eprj3_path, headless=headless) as sid:
            state = self.check_state(sid)
            waited = 0
            while not state.get("loaded") and waited < wait_seconds:
                time.sleep(3)
                waited += 3
                state = self.check_state(sid)
            state["waitedSeconds"] = waited
            return state

    # ---------- 高层：一次跑完 ----------
    def export_all(self, eprj3_path: str | os.PathLike[str] | None = None,
                   out_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
        """打开会话 → 导出 BOM/网表/DRC → 落盘到 out_dir → 关闭会话。

        返回 {bom_path, netlist_path, drc_path, drc}，均为真实 CLI 产物。
        """
        outdir = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="eprj3-doctor-"))
        outdir.mkdir(parents=True, exist_ok=True)

        bom_path = outdir / "BOM.cli.csv"
        net_path = outdir / "netlist.cli.net"
        drc_path = outdir / "DRC.cli.json"

        with self.session(eprj3_path) as sid:
            bom_text = self.export_bom(sid)
            net_text = self.export_netlist(sid)
            drc = self.check_drc(sid)

        bom_path.write_text(bom_text, encoding="utf-8")
        net_path.write_text(net_text, encoding="utf-8")
        drc_path.write_text(json.dumps(drc, ensure_ascii=False, indent=2), encoding="utf-8")

        return {
            "bom_path": str(bom_path),
            "netlist_path": str(net_path),
            "drc_path": str(drc_path),
            "drc": drc,
        }


def probe_help(name: str = "lceda-pro", timeout: int = 20) -> tuple[bool, str]:
    """读取 CLI --help，用于运行时发现可用命令（不靠记忆）。"""
    exe = shutil.which(name)
    if not exe:
        return False, "CLI 不可用"
    try:
        proc = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=timeout)
        return True, (proc.stdout or proc.stderr)
    except (subprocess.SubprocessError, OSError) as exc:
        return False, str(exc)
