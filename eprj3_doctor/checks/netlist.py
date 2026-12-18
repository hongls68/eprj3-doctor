"""网表检查器：检测悬空网络与疑似未连接引脚。

真实读取网表文件（JSON 或 .net），解析网络节点与引脚，检查：
  - 只含 1 个引脚的网络（悬空网络，通常是漏连）；
  - 空网络（无任何引脚）。

支持两种格式：
  1) JSON：[{"net": "GND", "pins": ["U1-1", "C1-2"]}, ...]
  2) 简化 .net：每行 "NET_NAME pin1 pin2 ..."
"""
from __future__ import annotations

import json
from pathlib import Path

from ..models import CheckResult, Finding, NetNode, ProjectInfo, Severity
from .base import Checker


class NetlistChecker(Checker):
    name = "netlist"

    def check(self, info: ProjectInfo, root: Path) -> CheckResult:
        findings: list[Finding] = []

        for rel in info.netlist_files:
            full = root / rel
            if not full.is_file():
                continue
            if full.suffix.lower() == ".json" or "netlist" in rel.lower():
                nodes, parse_err = self._read_json(full, rel)
            else:
                nodes, parse_err = self._read_net(full, rel)

            if parse_err:
                findings.append(parse_err)
                continue

            if not nodes:
                findings.append(Finding(
                    severity=Severity.WARNING,
                    code="NET_NO_NODES",
                    message=f"网表 {rel} 未解析出任何网络节点。",
                    location=rel,
                    suggestion="确认网表格式受支持（JSON 数组或每行一个网络）。",
                ))
                continue

            for node in nodes:
                pin_count = len([p for p in node.pins if p.strip()])
                if pin_count == 0:
                    findings.append(Finding(
                        severity=Severity.ERROR,
                        code="NET_EMPTY",
                        message=f"网络 {node.net_name} 没有任何引脚连接。",
                        location=f"{rel} :: {node.net_name}",
                        suggestion="检查该网络是否遗漏了器件连接。",
                    ))
                elif pin_count == 1:
                    findings.append(Finding(
                        severity=Severity.WARNING,
                        code="NET_SINGLE_PIN",
                        message=f"网络 {node.net_name} 只有 1 个引脚（{node.pins[0]}），疑似悬空。",
                        location=f"{rel} :: {node.net_name}",
                        suggestion="确认是否为测试点/的配置引脚；否则补上连接。",
                    ))

        return CheckResult(checker=self.name, findings=findings)

    @staticmethod
    def _read_json(full: Path, rel: str) -> tuple[list[NetNode], Finding | None]:
        try:
            data = json.loads(full.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            return [], Finding(
                severity=Severity.WARNING,
                code="NET_READ_FAILED",
                message=f"无法解析网表 {rel}: {exc}",
                location=rel,
                suggestion="确认文件为合法 JSON。",
            )

        if isinstance(data, dict):
            # 兼容 {"nets": [...]} 包装形式
            data = data.get("nets", data.get("nodes", []))
        if not isinstance(data, list):
            return [], Finding(
                severity=Severity.WARNING,
                code="NET_BAD_FORMAT",
                message=f"网表 {rel} 顶层结构不是数组。",
                location=rel,
                suggestion="使用格式 [{\"net\": ..., \"pins\": [...]}]。",
            )

        nodes: list[NetNode] = []
        for entry in data:
            if isinstance(entry, dict):
                net = str(entry.get("net", entry.get("net_name", "")))
                pins = entry.get("pins", entry.get("nodes", []))
                if isinstance(pins, str):
                    pins = pins.split()
                nodes.append(NetNode(net_name=net, pins=[str(p) for p in pins]))
        return nodes, None

    @staticmethod
    def _read_net(full: Path, rel: str) -> tuple[list[NetNode], Finding | None]:
        try:
            lines = full.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            return [], Finding(
                severity=Severity.WARNING,
                code="NET_READ_FAILED",
                message=f"无法读取网表 {rel}: {exc}",
                location=rel,
                suggestion="确认文件编码为 UTF-8。",
            )

        nodes: list[NetNode] = []
        for line in lines:
            line = line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            parts = line.split()
            nodes.append(NetNode(net_name=parts[0], pins=parts[1:]))
        return nodes, None
