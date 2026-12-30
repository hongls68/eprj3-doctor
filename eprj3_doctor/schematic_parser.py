"""真实原理图解析器：直接读取嘉立创EDA专业版 .esch2 工程数据。

这是"真实接入 .eprj3 工程数据"的核心实现，不依赖 EDA 登录或 CLI 会话：
  - 解析 .esch2 的逐行 JSON（每行 ``{head}||{payload}``）；
  - 通过 COMPONENT(id, partId) 桥接 ATTR 的 parentId/partId，
    精确提取 294 个真实器件（位号/立创编号/名称）；
  - 统计真实 WIRE / PIN 数量；
  - 产出可直接喂给 BOMChecker 的真实 BOM 行。

数据全部来自真实工程文件，无预设结果。这个工程来自嘉立创官方教程的
"提示符徽章"四层板参考工程（294 器件，可下单）。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .models import BOMItem


@dataclass
class ParsedComponent:
    """从真实原理图解析出的一个器件。"""

    component_id: str
    symbol_id: str
    designator: str = ""
    lcsc: str = ""
    name: str = ""
    footprint: str = ""


@dataclass
class SchematicStats:
    """真实原理图的统计信息。"""

    source: str
    component_count: int = 0
    wire_count: int = 0
    pin_count: int = 0
    components: list[ParsedComponent] = field(default_factory=list)

    @property
    def real_bom(self) -> list[BOMItem]:
        """由真实器件聚合出 BOM 行。"""
        return [
            BOMItem(ref=c.designator, name=c.name, lcsc=c.lcsc)
            for c in self.components if c.designator
        ]

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "component_count": self.component_count,
            "wire_count": self.wire_count,
            "pin_count": self.pin_count,
            "parsed_components": len(self.components),
            "with_designator": sum(1 for c in self.components if c.designator),
            "with_lcsc": sum(1 for c in self.components if c.lcsc),
        }


class SchematicParseError(Exception):
    """原理图解析失败。"""


def iter_records(path: Path):
    """逐行解析 .esch2：返回 (head_dict, payload_dict_or_None)。"""
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or "||" not in line:
                continue
            head_s, _, payload_s = line.partition("||")
            try:
                head = json.loads(head_s)
            except json.JSONDecodeError:
                continue
            payload = None
            if payload_s.strip():
                try:
                    payload = json.loads(payload_s.rstrip("|"))
                except json.JSONDecodeError:
                    payload = None
            yield head, payload


class SchematicParser:
    """解析 .esch2 真实原理图，做三表关联提取真实器件。"""

    def parse(self, path: str | Path) -> SchematicStats:
        path = Path(path)
        if not path.is_file():
            raise SchematicParseError(f"原理图文件不存在: {path}")

        stats = SchematicStats(source=str(path))
        # component_id -> symbol_id（COMPONENT.id -> partId）
        comp_symbol: dict[str, str] = {}
        # 符号定义 id（COMPONENT.partId 与带 partId 的库 ATTR），用于识别库占位属性
        symbol_ids: set[str] = set()
        # ATTR 分两类索引
        attr_by_parent: dict[str, dict[str, str]] = {}  # parentId(=component id) -> {key: value}
        attr_by_symbol: dict[str, dict[str, str]] = {}  # partId(=symbol id) -> {key: value}

        for head, payload in iter_records(path):
            typ = head.get("type")
            if typ == "COMPONENT":
                stats.component_count += 1
                cid = head.get("id")
                if payload and cid:
                    sym = payload.get("partId")
                    if sym:
                        comp_symbol[str(cid)] = str(sym)
                        symbol_ids.add(str(sym))
            elif typ == "WIRE":
                stats.wire_count += 1
            elif typ == "PIN":
                stats.pin_count += 1
            elif typ == "ATTR" and payload and isinstance(payload, dict):
                key, value = payload.get("key"), payload.get("value")
                if not key or value is None:
                    continue
                # key 强制为字符串：畸形文件中可能是 list/dict（unhashable），
                # 直接当 dict 键会 TypeError 崩溃（fuzz 实测 bug #12）
                key = str(key)
                value = str(value)
                parent = payload.get("parentId")
                sym = payload.get("partId")
                if parent:
                    attr_by_parent.setdefault(str(parent), {})[key] = value
                if sym:
                    symbol_ids.add(str(sym))
                    attr_by_symbol.setdefault(str(sym), {})[key] = value

        # 三表关联：每个 COMPONENT 用 id 找 parent 属性，用 symbol id 找 symbol 属性
        seen: set[str] = set()
        for cid, sym in comp_symbol.items():
            parent_attrs = attr_by_parent.get(cid, {})
            symbol_attrs = attr_by_symbol.get(sym, {})
            # 合并：parent 优先（更贴近器件实例），symbol 兜底
            merged = {**symbol_attrs, **parent_attrs}
            des = merged.get("Designator", "")
            lcsc = merged.get("Supplier Part") or merged.get("LCSC Part Name") or ""
            name = merged.get("Name") or merged.get("Device") or ""
            fp = merged.get("Footprint") or ""
            stats.components.append(ParsedComponent(
                component_id=cid, symbol_id=sym,
                designator=des, lcsc=lcsc, name=name, footprint=fp,
            ))
            seen.add(cid)

        # 有些 ATTR 只有 parentId 没有对应 COMPONENT 记录，也纳入；
        # 但 parentId 指向库符号定义（如 LED 库占位位号 parentId==partId==KT-0603R.1）
        # 的不是工程里的器件实例，必须排除，否则误报 SCH_MISSING_LCSC / SCH_UNANNOTATED。
        for cid, attrs in attr_by_parent.items():
            if cid in seen or cid in symbol_ids:
                continue
            if "Supplier Part" in attrs or "Designator" in attrs:
                stats.components.append(ParsedComponent(
                    component_id=cid, symbol_id="",
                    designator=attrs.get("Designator", ""),
                    lcsc=attrs.get("Supplier Part") or attrs.get("LCSC Part Name") or "",
                    name=attrs.get("Name") or attrs.get("Device") or "",
                    footprint=attrs.get("Footprint") or "",
                ))

        return stats

    def parse_to_bom(self, path: str | Path) -> list[BOMItem]:
        """解析并直接返回真实 BOM 行。"""
        return self.parse(path).real_bom
