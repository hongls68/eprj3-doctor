"""网表检查器：检测悬空网络与疑似未连接引脚。

真实读取网表文件，解析网络节点与引脚，检查：
  - 只含 1 个引脚的网络（悬空网络，通常是漏连）；
  - 空网络（无任何引脚）；
  - 未连接引脚（.enet 格式中 net 为空的引脚，INFO 级汇总）。

按文件内容嗅探（而非扩展名）分派解析器，支持三种格式：
  1) 简化 JSON：[{"net": "GND", "pins": ["U1-1", "C1-2"]}, ...]
     或 {"nets": [...]} 包装形式；
  2) 嘉立创EDA专业版 .enet（live 导出的真实网表格式）：顶层为
     {version, projectId, components: {id: {props, pinInfoMap}}}，
     网络归属藏在 pinInfoMap[pin].net 中，据此重建 网络→引脚 映射；
  3) 简化 .net 文本：每行 "NET_NAME pin1 pin2 ..."。

编码兼容 UTF-8（含 BOM）与 GBK/GB18030 回退。
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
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
            nodes, parse_err, unconnected = self._read(full, rel)

            if parse_err:
                findings.append(parse_err)
                continue

            if not nodes:
                findings.append(Finding(
                    severity=Severity.WARNING,
                    code="NET_NO_NODES",
                    message=f"网表 {rel} 未解析出任何网络节点。",
                    location=rel,
                    suggestion="确认网表格式受支持（简化 JSON / .enet / 每行一个网络）。",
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

            if unconnected:
                sample = "、".join(unconnected[:8])
                findings.append(Finding(
                    severity=Severity.INFO,
                    code="NET_UNCONNECTED_PINS",
                    message=(f"网表有 {len(unconnected)} 个未连接引脚"
                             f"（如 {sample}{' 等' if len(unconnected) > 8 else ''}）。"),
                    location=rel,
                    suggestion="NC/悬空脚属正常设计；若其中有功能引脚请检查漏连。",
                ))

        return CheckResult(checker=self.name, findings=findings)

    # ---------- 读取与格式分派 ----------
    def _read(self, full: Path, rel: str) -> tuple[list[NetNode], Finding | None, list[str]]:
        """读取网表，返回 (网络节点, 解析错误, 未连接引脚列表)。

        按内容首字符嗅探：{/[ 走 JSON 族（.enet 或简化格式），
        否则按简化文本处理——不依赖扩展名，避免 .net 实为 JSON
        （嘉立创 .enet 就是 JSON）时被误判为 Protel 文本。
        """
        try:
            raw = full.read_bytes()
        except OSError as exc:
            return [], Finding(
                severity=Severity.WARNING,
                code="NET_READ_FAILED",
                message=f"无法读取网表 {rel}: {exc}",
                location=rel,
                suggestion="确认文件存在且未被占用。",
            ), []
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gb18030", errors="replace")

        head = text.lstrip()[:1]
        if head in ("{", "["):
            # 先试 JSON 解析（单行 JSON 数组可能长得像 Protel [NETNAME]，
            # 必须以能否解析为准，不能只看首行形状）
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                data = None
            if data is not None:
                return self._parse_json_data(data, rel)
            # JSON 解析失败：首个非空行是整行 [NETNAME] 的按 Protel 文本读
            if self._looks_protel_bracket(text):
                return self._parse_net_text(text), None, []
            return [], Finding(
                severity=Severity.WARNING,
                code="NET_READ_FAILED",
                message=f"无法解析网表 {rel}: JSON 解析失败",
                location=rel,
                suggestion="确认文件为合法 JSON 或简化文本网表。",
            ), []
        return self._parse_net_text(text), None, []

    @staticmethod
    def _looks_protel_bracket(text: str) -> bool:
        """首个非空行是否以 [NETNAME] 开头（Protel 声明格式）。

        用 match 而非 fullmatch：内联格式 ``[GND] U1-1 C1-2``
        声明行后跟引脚，整行不是纯 [NETNAME]，但仍是括号格式。
        """
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            return bool(re.match(r"\[[^\]]+\]", line))
        return False

    @classmethod
    def _parse_json_data(cls, data, rel: str) -> tuple[list[NetNode], Finding | None, list[str]]:
        if isinstance(data, dict) and cls._is_enet(data):
            return cls._parse_enet(data)

        if isinstance(data, dict):
            # 兼容 {"nets": [...]} / {"nodes": [...]} 包装形式
            data = data.get("nets", data.get("nodes", []))
        if not isinstance(data, list):
            return [], Finding(
                severity=Severity.WARNING,
                code="NET_BAD_FORMAT",
                message=f"网表 {rel} 顶层结构不是数组。",
                location=rel,
                suggestion="使用格式 [{\"net\": ..., \"pins\": [...]}]。",
            ), []

        nodes: list[NetNode] = []
        for entry in data:
            if isinstance(entry, dict):
                net = str(entry.get("net", entry.get("net_name", "")))
                pins = entry.get("pins", entry.get("nodes", []))
                if isinstance(pins, str):
                    pins = pins.split()
                elif not isinstance(pins, (list, tuple)):
                    pins = []
                nodes.append(NetNode(net_name=net, pins=[str(p) for p in pins]))
        return nodes, None, []

    @staticmethod
    def _is_enet(data: dict) -> bool:
        """判定嘉立创EDA专业版 .enet：components 内挂 pinInfoMap。"""
        comps = data.get("components")
        if not isinstance(comps, dict):
            return False
        return any(isinstance(c, dict) and isinstance(c.get("pinInfoMap"), dict)
                   for c in comps.values())

    @staticmethod
    def _parse_enet(data: dict) -> tuple[list[NetNode], None, list[str]]:
        """解析 .enet：从 Designator + pinInfoMap 重建 网络→引脚 映射。

        .enet 顶层没有 nets 数组（真实导出实测），网络归属在
        components[id].pinInfoMap[pin].net；net 为空串即未连接引脚。
        """
        pins_by_net: dict[str, list[str]] = defaultdict(list)
        unconnected: list[str] = []
        for cid, comp in data["components"].items():
            if not isinstance(comp, dict):
                continue
            props = comp.get("props")
            if not isinstance(props, dict):
                props = {}
            des = str(props.get("Designator") or cid)
            pin_map = comp.get("pinInfoMap") or {}
            if not isinstance(pin_map, dict):
                continue
            for pin_key, pin_info in pin_map.items():
                if not isinstance(pin_info, dict):
                    continue
                number = str(pin_info.get("number") or pin_info.get("name") or pin_key)
                net = str(pin_info.get("net") or "").strip()
                if net:
                    pins_by_net[net].append(f"{des}-{number}")
                else:
                    unconnected.append(f"{des}-{number}")
        nodes = [NetNode(net_name=name, pins=pins)
                 for name, pins in sorted(pins_by_net.items())]
        return nodes, None, unconnected

    @staticmethod
    def _parse_net_text(text: str) -> list[NetNode]:
        """简化文本格式，兼容两种变体：

        1) Protel 括号格式：``[NETNAME]`` 声明行 + 其后若干引脚行
           （mock CLI 与部分真实导出用这种）；
        2) 简化格式：每行 ``NET_NAME pin1 pin2 ...``。

        判定：只要出现以 ``[名字]`` 开头的行就按括号格式解析，
        否则按简化格式。否则 ``[GND]`` 会被当成"网络名 [GND]、0 引脚"
        而误报 NET_EMPTY（历史 bug）。
        """
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        nodes: list[NetNode] = []

        # 括号格式：[NETNAME] 声明 + 归属其后的引脚行
        if any(re.match(r"^\[[^\]]+\]", ln) for ln in lines):
            current: NetNode | None = None
            for line in lines:
                if line.startswith(("#", ";")):
                    continue
                m = re.match(r"^\[([^\]]+)\]\s*(.*)$", line)
                if m:
                    current = NetNode(net_name=m.group(1).strip(), pins=[])
                    nodes.append(current)
                    rest = m.group(2).strip()
                    if rest:
                        current.pins.extend(rest.split())
                elif current is not None:
                    # 声明行之后的裸引脚行归属当前网络
                    current.pins.extend(line.split())
                # 任何声明之前的孤立引脚行无法归属，忽略
            return nodes

        # 简化格式：每行一个网络
        for line in lines:
            if line.startswith(("#", ";")):
                continue
            parts = line.split()
            nodes.append(NetNode(net_name=parts[0], pins=parts[1:]))
        return nodes
