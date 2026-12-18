"""工程扫描器：发现 .eprj3 工程结构与可体检的数据文件。

扫描是纯只读操作，真实 traverse 用户给定的工程目录，不生成、
不修改任何工程文件。识别到的文件路径均记录为相对工程根目录的
POSIX 风格字符串，保证跨平台可复现。
"""
from __future__ import annotations

import os
from pathlib import Path

from .models import ProjectInfo

# 目录遍历时忽略的常见无关目录
_IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".idea", ".vscode", "output", "gerber"}

# 归档/生产类文件的后缀，不作为 BOM 或网表候选
_ARCHIVE_SUFFIXES = {".zip", ".rar", ".7z", ".gz", ".tar"}


class ProjectScanner:
    """扫描一个嘉立创EDA文件夹工程，产出 ProjectInfo。"""

    def scan(self, root: str | os.PathLike[str]) -> ProjectInfo:
        root_path = Path(root).expanduser().resolve()
        if not root_path.exists():
            raise FileNotFoundError(f"工程路径不存在: {root_path}")
        if not root_path.is_dir():
            raise NotADirectoryError(f"工程路径不是目录: {root_path}")

        info = ProjectInfo(root=str(root_path))

        for dirpath, dirnames, filenames in os.walk(root_path):
            # 原地过滤忽略目录，减少无意义遍历
            dirnames[:] = [d for d in dirnames if d not in _IGNORE_DIRS]

            rel_dir = Path(dirpath).relative_to(root_path)
            for name in filenames:
                path = Path(dirpath) / name
                rel = (rel_dir / name).as_posix()
                suffix = path.suffix.lower()

                if suffix == ".eprj3":
                    info.eprj3_files.append(rel)
                elif suffix in {".csv", ".xlsx", ".xls"}:
                    # BOM 导出常见为 CSV/XLSX
                    info.bom_files.append(rel)
                elif suffix in {".net", ".netlist"} or self._looks_like_netlist(name, suffix):
                    info.netlist_files.append(rel)

                # 原理图 / PCB 数据文件（专业版工程内 sch/ pcb/ 目录）
                # 兼容旧格式(.sch/.pcb)与 4.x 真实格式(.esch2/.epcb2/.ecfg)
                sch_suffixes = {".sch", ".esch", ".esch2"}
                pcb_suffixes = {".pcb", ".prjpcb", ".epcb", ".epcb2"}
                if suffix in sch_suffixes | pcb_suffixes:
                    if "sch" in rel_dir.parts or suffix in sch_suffixes:
                        info.sch_files.append(rel)
                    elif "pcb" in rel_dir.parts or suffix in pcb_suffixes:
                        info.pcb_files.append(rel)

        # 排序保证输出稳定
        for files in (
            info.eprj3_files, info.sch_files, info.pcb_files,
            info.bom_files, info.netlist_files,
        ):
            files.sort()

        return info

    @staticmethod
    def _looks_like_netlist(name: str, suffix: str) -> bool:
        lower = name.lower()
        if suffix in _ARCHIVE_SUFFIXES:
            return False
        return lower.endswith("netlist.json") or "netlist" in lower and suffix in {".json", ".txt"}
