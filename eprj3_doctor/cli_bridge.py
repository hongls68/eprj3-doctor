"""lceda-pro CLI 桥接：可选地从真实 .eprj3 工程导出数据。

本模块通过子进程调用嘉立创EDA专业版内置的 lceda-pro CLI（若已安装），
实现"真正接入 EDA 工程数据"。设计原则：
  - 只读探测，不修改工程文件；
  - CLI 不可用时优雅降级，返回清晰状态，不阻断静态体检；
  - 所有命令带超时，避免子进程挂死。

注意：CLI 的具体子命令随客户端版本演进，本模块以 --help 探测能力，
导出命令以 documented 的 doc/export 家族为准；调用方应核对返回值。
"""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from typing import Any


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


def detect_cli(name: str = "lceda-pro", timeout: int = 15) -> CLIStatus:
    """在 PATH 中探测 lceda-pro，并尝试读取版本。"""
    exe = shutil.which(name)
    if not exe:
        return CLIStatus(
            available=False,
            note=f"未在 PATH 中找到 {name}。安装嘉立创EDA专业版桌面客户端 v4.1.70+ 后可启用真实工程导出。",
        )

    version = ""
    try:
        out = subprocess.run(
            [exe, "--version"],
            capture_output=True, text=True, timeout=timeout,
        )
        version = (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr).strip() else ""
    except (subprocess.SubprocessError, OSError) as exc:
        return CLIStatus(available=True, executable=exe, note=f"找到可执行文件，但版本探测失败: {exc}")

    return CLIStatus(available=True, executable=exe, version=version, note="CLI 可用。")


def run_help(name: str = "lceda-pro", timeout: int = 20) -> tuple[bool, str]:
    """读取 CLI --help，用于运行时发现可用命令（不依赖硬编码记忆）。"""
    exe = shutil.which(name)
    if not exe:
        return False, "CLI 不可用"
    try:
        out = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=timeout)
        return True, (out.stdout or out.stderr)
    except (subprocess.SubprocessError, OSError) as exc:
        return False, str(exc)
