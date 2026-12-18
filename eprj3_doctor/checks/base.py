"""检查器基类。"""
from __future__ import annotations

from pathlib import Path

from ..models import CheckResult, ProjectInfo


class Checker:
    """所有体检检查器的抽象基类。"""

    name = "base"

    def check(self, info: ProjectInfo, root: Path) -> CheckResult:
        """对工程执行检查，返回结果。子类必须实现。"""
        raise NotImplementedError
