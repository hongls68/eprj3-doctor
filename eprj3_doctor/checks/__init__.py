"""体检检查器集合。

每个检查器继承 Checker 基类，接收 ProjectInfo（以及工程根目录），
返回 CheckResult。检查器之间互相独立，便于单独测试与扩展。
"""
from .base import Checker
from .bom import BOMChecker
from .consistency import ConsistencyChecker
from .integrity import IntegrityChecker
from .netlist import NetlistChecker
from .schematic import SchematicChecker

__all__ = [
    "Checker",
    "BOMChecker",
    "ConsistencyChecker",
    "IntegrityChecker",
    "NetlistChecker",
    "SchematicChecker",
]

# 默认启用顺序
DEFAULT_CHECKERS: list[type[Checker]] = [
    IntegrityChecker,
    BOMChecker,
    NetlistChecker,
    SchematicChecker,
]
