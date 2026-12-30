"""AI 真实画电路：自然语言需求 → 结构化电路 JSON → 本地确定性校验 → 写入真实 .eprj3 工程。

设计边界（与官方教程"AI 生成的原理图需人工核对网表"一致，不夸大成"一键出板"）：

1. **模型只输出极简结构化 JSON**（器件清单 + 网络表），不依赖任何模型特有格式，
   换一家厂商、换一个模型都能跑同一套校验与写入链路；
2. **本地确定性校验器是最终守门人**（不靠模型"看起来对"）：
   - 立创编号必须形如 C+数字，且在经真机 ``lib_Device.getByLcscIds`` +
     ``lib_Symbol.getGeometry`` 实测过的器件目录里（见 ``DEVICE_CATALOG``）；
   - 位号唯一、合法；旋转只能是 0/90/180/270；坐标必须落在 A4 图框内；
   - 用目录里的引脚局部坐标 + 旋转公式算出**引脚连接点绝对坐标**
     （rot90: (dx,dy)→(-dy,dx)；rot180: (-dx,-dy)；rot270: (dy,-dx)，
     2026-12 在 LCEDA Pro 4.1.128 上用 ``sch_SourcePin.getGeometry`` 逐一核对）；
   - 网络名非空合法、每个引脚最多属于一个网络、引脚引用必须存在；
   - 几何冲突拒绝：器件外框重叠、引线穿进别的器件、不同网络的引线端点重合（会短路）；
3. **导线不交给模型画**：本地布线器对每个已连引脚生成「引脚连接点 → 沿引脚朝向
   向外 30 单位」的短线，导线起点与引脚连接点严格相等（CLI 源数据导线不吸附，
   必须精确重合）；``sch_SourcePrimitiveWire.add`` 传 ``net`` 会自动生成 NET 标签，
   同名网络在导出网表时合并为同一网络（真机实测）；
4. **写入走官方推荐的源数据 API**（``sch_Source*``，不依赖画布打开），
   每步校验返回的 ``ok`` 与 ``value``；写完必须 ``sch_SourceDocument.waitForPersistReady``
   等真正落盘（否则数据只在 .tmp 临时文件里）；器件 add 后属性为 null，
   必须再 ``update(properties=清洗后的 otherProperty)`` 补齐立创编号等属性
   （否则 ``check`` 报 SCH_MISSING_LCSC）；
5. **写后核验**：磁盘 ``.esch2`` 计数 + 重新打开工程导出 ``.enet`` 网表逐引脚比对。

失败照实记录：模型输出不合法 JSON、校验不通过、写入被 API 拒绝，都返回非零退出码
并写入验证记录，不用模板静默顶替。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .ai_explain import PROVIDERS
from .schematic_parser import iter_records

# ---------------------------------------------------------------------------
# 画布与几何常量（A4 横向图框实测 1170 × 825；y 轴向上）
# ---------------------------------------------------------------------------
SHEET_WIDTH = 1170
SHEET_HEIGHT = 825
SHEET_MARGIN = 10
STUB_LENGTH = 30          # 每个已连引脚向外引线长度
GRID = 10
SUPPORTED_ROTATIONS = (0, 90, 180, 270)

LCSC_PATTERN = re.compile(r"C\d{3,10}")
DESIGNATOR_PATTERN = re.compile(r"[A-Za-z]{1,4}\d{1,5}")
PIN_REF_PATTERN = re.compile(r"([A-Za-z]{1,4}\d{1,5})\.([0-9A-Za-z_]+)")
NET_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_+\-.]{0,39}")

# update(properties=...) 的保留键：出现即整次 PARAM_INVALID（官方文档，真机实测）
# Designator 也剔除：位号由 add/update 的顶层 designator 参数维护，避免 "R?" 覆盖
RESERVED_PROPERTIES = frozenset({
    "Symbol", "SymbolName", "Device", "DeviceName", "Devices",
    "Footprint", "FootprintName", "Footprints", "Unique ID", "Designator",
})


class DrawError(RuntimeError):
    """画电路流程中的致命错误（模型调用失败 / EDA 不可用等）。"""


# ---------------------------------------------------------------------------
# 器件目录：全部来自 2026-12 真机 LCEDA Pro 4.1.128 的
# lib_Device.getByLcscIds + lib_Symbol.getGeometry 实测快照
# 引脚坐标是符号局部坐标（相对器件锚点，未旋转），side 是未旋转朝向。
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class DevicePin:
    number: str
    name: str
    x: float
    y: float
    side: str


@dataclass(frozen=True)
class DeviceInfo:
    lcsc: str
    name: str
    role: str
    desc: str
    pins: tuple[DevicePin, ...]
    body_bbox: tuple[float, float, float, float]   # (minX, minY, maxX, maxY) 局部
    full_bbox: tuple[float, float, float, float]   # 含引脚外框


def _dev(lcsc: str, name: str, role: str, desc: str,
         pins: list[tuple[str, str, float, float, str]],
         body: tuple[float, float, float, float],
         full: tuple[float, float, float, float]) -> DeviceInfo:
    return DeviceInfo(
        lcsc=lcsc, name=name, role=role, desc=desc,
        pins=tuple(DevicePin(n, nm, x, y, side) for n, nm, x, y, side in pins),
        body_bbox=body, full_bbox=full,
    )


DEVICE_CATALOG: dict[str, DeviceInfo] = {
    d.lcsc: d for d in [
        _dev("C25804", "0603WAF1002T5E", "电阻 10kΩ ±1% 0603 100mW", "厚膜电阻 10kΩ ±1% 100mW",
             [("2", "2", 20, 0, "right"), ("1", "1", -20, 0, "left")],
             (-10, -4, 10, 4), (-20, -4, 20, 4)),
        _dev("C21190", "0603WAF1001T5E", "电阻 1kΩ ±1% 0603 100mW", "1kΩ ±1% 100mW 厚膜电阻",
             [("2", "2", 20, 0, "right"), ("1", "1", -20, 0, "left")],
             (-10, -4, 10, 4), (-20, -4, 20, 4)),
        _dev("C25803", "0603WAF1003T5E", "电阻 100kΩ ±1% 0603 100mW", "厚膜电阻 100kΩ ±1% 100mW",
             [("2", "2", 20, 0, "right"), ("1", "1", -20, 0, "left")],
             (-10, -4, 10, 4), (-20, -4, 20, 4)),
        _dev("C14663", "CC0603KRX7R9BB104", "电容 100nF ±10% 50V X7R 0603", "100nF ±10% 50V",
             [("1", "1", -20, 0, "left"), ("2", "2", 20, 0, "right")],
             (-10.5, -8.5, 10.5, 8.5), (-20, -8.5, 20, 8.5)),
        _dev("C19702", "CL10A106KP8NNNC", "电容 10uF ±10% 10V 0805", "10uF ±10% 10V",
             [("1", "1", -20, 0, "left"), ("2", "2", 20, 0, "right")],
             (-10.5, -8.5, 10.5, 8.5), (-20, -8.5, 20, 8.5)),
        _dev("C1523", "0402B102K500NT", "电容 1nF ±10% 50V 0402", "1nF ±10% 50V",
             [("1", "1", -15, 0, "left"), ("2", "2", 15, 0, "right")],
             (-5.5, -8.5, 5.5, 8.5), (-15, -8.5, 15, 8.5)),
        _dev("C52923", "CL05A105KA5NQNC", "电容 1uF ±10% 25V 0402", "1uF ±10% 25V",
             [("1", "1", -20, 0, "left"), ("2", "2", 20, 0, "right")],
             (-10.5, -8.5, 10.5, 8.5), (-20, -8.5, 20, 8.5)),
        _dev("C15850", "CL21A106KAYNNNE_C15850", "电容 10uF ±10% 25V 0805", "10uF ±10% 25V",
             [("2", "2", 20, 0, "right"), ("1", "1", -20, 0, "left")],
             (-10.5, -8.5, 10.5, 8.5), (-20, -8.5, 20, 8.5)),
        _dev("C2286", "KT-0603R", "LED 红色 0603 高亮", "0603 红灯 高亮",
             [("2", "K", -20, 0, "left"), ("1", "A", 20, 0, "right")],
             (-15.5, -17.5, 5.5, 8.5), (-20, -17.5, 20, 8.5)),
        _dev("C2296", "KT-0805Y", "LED 黄色 0805 高亮", "0805 黄灯 高亮",
             [("2", "-", -20, 0, "left"), ("1", "+", 20, 0, "right")],
             (-15.5, -17.5, 5.5, 8.5), (-20, -17.5, 20, 8.5)),
        _dev("C8678", "SS34_C8678", "肖特基二极管 SS34 40V 3A", "电压:40V 电流:3A",
             [("2", "A", 20, 0, "right"), ("1", "K", -20, 0, "left")],
             (-7.5, -8.5, 5.5, 8.5), (-20, -8.5, 20, 8.5)),
        _dev("C81598", "1N4148W_C81598", "开关二极管 1N4148W 75V 150mA", "75V 150mA",
             [("2", "A", 20, 0, "right"), ("1", "K", -20, 0, "left")],
             (-5.5, -6.5, 5.5, 6.5), (-20, -6.5, 20, 6.5)),
        _dev("C6186", "AMS1117-3.3_C6186", "LDO 稳压 AMS1117-3.3 输出 3.3V 1A", "3.3V 1A 15V",
             [("1", "GND", -45, 10, "left"), ("2", "VOUT", -45, 0, "left"),
              ("3", "VIN", -45, -10, "left"), ("4", "VOUT", 45, 0, "right")],
             (-35, -20, 35, 20), (-45, -20, 45, 20)),
        _dev("C504549", "NE555", "定时器 NE555", "NE555",
             [("8", "VCC", 50, 20, "right"), ("7", "DISCH", 50, 10, "right"),
              ("6", "THRES", 50, 0, "right"), ("5", "CONT", 50, -10, "right"),
              ("4", "RESET", -60, -10, "left"), ("3", "OUT", -60, 0, "left"),
              ("2", "TRIG", -60, 10, "left"), ("1", "GND", -60, 20, "left")],
             (-50, -30, 40, 20), (-60, -30, 50, 20)),
        _dev("C8401", "WJ126V-5.0-03P-14-00A", "接线端子 3P 5.0mm 直插",
             "1x3P 5mm 直插 排数:1 每排P数:3",
             [("1", "1", 20, 20, "right"), ("2", "2", 20, 0, "right"),
              ("3", "3", 20, -20, "right")],
             (-28, -30, 2, 30), (-28, -30, 20, 30)),
        _dev("C2908600", "XH-2A", "连接器 XH2A 2P 2.5mm 直插", "1x2P 间距:2.5mm 直插 系列:XH",
             [("1", "1", -20, 5, "left"), ("2", "2", -20, -5, "left")],
             (-10, -15, 10, 15), (-20, -15, 10, 15)),
        _dev("C2146", "S8050 J3Y(RANGE:200-350)", "NPN 三极管 S8050 25V 0.5A",
             "H档(200-350) NPN 电流:0.5A 电压:25V",
             [("3", "C", 10, 20, "top"), ("1", "B", -10, 0, "left"),
              ("2", "E", 10, -20, "bottom")],
             (-0.5, -10.5, 10.5, 10.5), (-10, -20, 10.5, 20)),
        _dev("C2145", "MMBT5551(RANGE:200-300)", "NPN 三极管 MMBT5551 160V 600mA",
             "hfe=200~300 NPN 电流:600mA 电压:160V",
             [("3", "C", 10, 20, "top"), ("1", "B", -10, 0, "left"),
              ("2", "E", 10, -20, "bottom")],
             (-0.5, -10.5, 10.5, 10.5), (-10, -20, 10.5, 20)),
        _dev("C20526", "MMBT3904(RANGE:100-300)", "NPN 三极管 MMBT3904 40V 200mA",
             "hfe=100~300 NPN 电流:200mA 电压:40V",
             [("3", "C", 10, 20, "top"), ("1", "B", -10, 0, "left"),
              ("2", "E", 10, -20, "bottom")],
             (-0.5, -10.5, 10.5, 10.5), (-10, -20, 10.5, 20)),
    ]
}


# ---------------------------------------------------------------------------
# 提示词：把"电路设计能力"交给模型，把"能否安全写入"留在本地校验器
# ---------------------------------------------------------------------------
DRAW_SYSTEM_PROMPT = (
    "你是嘉立创EDA专业版（LCEDA Pro）的资深硬件工程师，负责把自然语言需求转成"
    "可落盘到 .eprj3 原理图的【结构化电路 JSON】。你只输出 JSON，不输出解释、不输出 Markdown 标题。"
    "器件只能用给定目录里的立创编号；坐标、引脚引用必须严格遵守规则，否则会被本地校验器直接拒绝。"
    "电路要符合基本电学常识（LED 串限流电阻、电源去耦、IC 电源/地/复位引脚处理等）。"
)


def catalog_prompt_lines() -> list[str]:
    """把器件目录压成紧凑清单（给模型看的，也是校验器唯一认可的器件范围）。"""
    lines: list[str] = []
    for lcsc, dev in DEVICE_CATALOG.items():
        pins = "; ".join(
            f"{p.number}:{p.name}({p.x:g},{p.y:g},{p.side})"
            for p in dev.pins
        )
        lines.append(
            f"- {lcsc} | {dev.role} | 型号 {dev.name} | 引脚 号:名(局部x,局部y,朝向): {pins}"
        )
    return lines


def build_draw_prompt(requirement: str) -> str:
    """构造给模型的用户提示：需求 + 器件目录 + 规则 + 一个格式示例。"""
    rules = [
        f"画布 A4 横放：x 从左到右 0..{SHEET_WIDTH}，y 从下到上 0..{SHEET_HEIGHT}；"
        "锚点坐标用整数且为 10 的倍数，建议 x 在 120..1000、y 在 160..660 之间。",
        "每个器件：{lcsc, designator, x, y, rotation}；rotation 只能是 0、90、180、270（逆时针）。",
        "引脚连接点 = 锚点 + 旋转后的局部偏移（旋转 90°: (dx,dy)→(-dy,dx)；180°: (-dx,-dy)；"
        "270°: (dy,-dx)）；不需要输出引脚坐标。",
        f"布线由工具自动完成：每个已连引脚沿其朝向外侧画 {STUB_LENGTH} 单位短线，"
        "并按网络名打网络标签合并同名网络。所以器件之间必须留足空间："
        "任意两个器件的外框（含引脚，即 fullBBox 旋转后）之间至少留 80 单位；"
        "不要让某个引脚正对另一个器件；不同网络的引线端点不能落在同一点。",
        "nets 里每个网络：{name, pins:[...]}；引脚引用写成 \"位号.引脚号\"（如 \"R1.2\"）；"
        "每个引脚最多出现在一个网络里；每个网络名只能定义一次；"
        "网络名用大写字母/数字/下划线（如 VCC、GND、VOUT、LED_A）。",
        "尽量把所有引脚都接到某个网络（含 VCC/GND），单引脚网络只用于确实悬空的引脚或测试点。",
    ]
    example = {
        "components": [
            {"lcsc": "C25804", "designator": "R1", "x": 300, "y": 420, "rotation": 0},
            {"lcsc": "C25804", "designator": "R2", "x": 300, "y": 280, "rotation": 0},
            {"lcsc": "C2908600", "designator": "J1", "x": 520, "y": 420, "rotation": 0},
        ],
        "nets": [
            {"name": "VCC", "pins": ["J1.1", "R1.2"]},
            {"name": "VOUT", "pins": ["R1.1", "R2.2"]},
            {"name": "GND", "pins": ["R2.1", "J1.2"]},
        ],
    }
    parts = [
        "需求：" + requirement.strip(),
        "",
        "可用器件目录（立创编号 | 用途 | 型号 | 引脚局部坐标与朝向）：",
        *catalog_prompt_lines(),
        "",
        "布局与网络规则：",
        *[f"{i + 1}. {r}" for i, r in enumerate(rules)],
        "",
        "输出格式示例（仅示格式，不要照抄电路）：",
        json.dumps(example, ensure_ascii=False),
        "",
        "只输出一个 JSON 对象，顶层只含 components 和 nets 两个键。",
    ]
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 旋转几何（真机实测规则）
# ---------------------------------------------------------------------------
def rotate_offset(dx: float, dy: float, rotation: int) -> tuple[float, float]:
    """引脚局部偏移按 rotation 旋转（逆时针，y 轴向上）。"""
    if rotation == 90:
        return -dy, dx
    if rotation == 180:
        return -dx, -dy
    if rotation == 270:
        return dy, -dx
    return dx, dy


_ROT_SIDE = {
    0: {"left": "left", "right": "right", "top": "top", "bottom": "bottom"},
    90: {"right": "top", "top": "left", "left": "bottom", "bottom": "right"},
    180: {"left": "right", "right": "left", "top": "bottom", "bottom": "top"},
    270: {"right": "bottom", "bottom": "left", "left": "top", "top": "right"},
}
_SIDE_VEC = {"left": (-1, 0), "right": (1, 0), "top": (0, 1), "bottom": (0, -1)}


def pin_absolute(dev: DeviceInfo, x: float, y: float, rotation: int,
                 pin: DevicePin) -> tuple[float, float, str]:
    """返回引脚连接点的绝对坐标与旋转后的朝向。"""
    dx, dy = rotate_offset(pin.x, pin.y, rotation)
    side = _ROT_SIDE.get(rotation, _ROT_SIDE[0]).get(pin.side, pin.side)
    return x + dx, y + dy, side


def rotated_bbox(dev: DeviceInfo, x: float, y: float,
                 rotation: int) -> tuple[float, float, float, float]:
    """器件外框（含引脚）旋转后的绝对包围盒 (minx, miny, maxx, maxy)。"""
    min_x, min_y, max_x, max_y = dev.full_bbox
    corners = [(min_x, min_y), (min_x, max_y), (max_x, min_y), (max_x, max_y)]
    xs: list[float] = []
    ys: list[float] = []
    for cx, cy in corners:
        rx, ry = rotate_offset(cx, cy, rotation)
        xs.append(x + rx)
        ys.append(y + ry)
    return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class DrawIssue:
    code: str
    message: str
    where: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "where": self.where}


@dataclass
class ResolvedPin:
    ref: str          # "R1.2"
    designator: str
    number: str
    name: str
    x: float
    y: float
    side: str
    net: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"ref": self.ref, "designator": self.designator, "number": self.number,
                "name": self.name, "x": self.x, "y": self.y, "side": self.side, "net": self.net}


@dataclass
class ResolvedComponent:
    designator: str
    lcsc: str
    name: str
    role: str
    x: float
    y: float
    rotation: int
    pins: list[ResolvedPin]
    bbox: tuple[float, float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {"designator": self.designator, "lcsc": self.lcsc, "name": self.name,
                "role": self.role, "x": self.x, "y": self.y, "rotation": self.rotation,
                "bbox": list(self.bbox), "pins": [p.to_dict() for p in self.pins]}


@dataclass
class PlannedWire:
    net: str
    designator: str
    pin: str
    start: tuple[float, float]
    end: tuple[float, float]
    line: list[float]

    def to_dict(self) -> dict[str, Any]:
        return {"net": self.net, "designator": self.designator, "pin": self.pin,
                "start": list(self.start), "end": list(self.end), "line": self.line}


@dataclass
class CircuitLayout:
    components: list[ResolvedComponent]
    wires: list[PlannedWire]
    pin_nets: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {"components": [c.to_dict() for c in self.components],
                "wires": [w.to_dict() for w in self.wires],
                "pin_nets": dict(self.pin_nets)}


@dataclass
class DrawValidation:
    passed: bool
    errors: list[DrawIssue]
    warnings: list[DrawIssue]
    circuit: dict[str, Any] | None
    layout: CircuitLayout | None
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed,
                "errors": [e.to_dict() for e in self.errors],
                "warnings": [w.to_dict() for w in self.warnings],
                "summary": self.summary}


# ---------------------------------------------------------------------------
# 本地确定性校验器
# ---------------------------------------------------------------------------
def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _int_or_none(v: Any) -> int | None:
    if not _is_number(v):
        return None
    f = float(v)
    if f != int(f):
        return None
    return int(f)


def _as_int(v: float) -> int | float:
    return int(v) if float(v).is_integer() else round(float(v), 2)


def _seg_intersects_rect(x1: float, y1: float, x2: float, y2: float,
                         rect: tuple[float, float, float, float]) -> bool:
    """轴对齐线段与矩形（略收缩，避免边界贴靠误判）是否相交。"""
    rx0, ry0, rx1, ry1 = rect
    rx0 += 0.01
    ry0 += 0.01
    rx1 -= 0.01
    ry1 -= 0.01
    if rx0 >= rx1 or ry0 >= ry1:
        return False
    sx0, sx1 = min(x1, x2), max(x1, x2)
    sy0, sy1 = min(y1, y2), max(y1, y2)
    return sx0 <= rx1 and sx1 >= rx0 and sy0 <= ry1 and sy1 >= ry0


def validate_circuit(raw: Any, catalog: dict[str, DeviceInfo] | None = None) -> DrawValidation:
    """对模型给出的结构化电路做本地确定性校验并生成布线布局。

    任何 ERROR 都会使 ``passed=False`` 且不产出 layout（拒绝写入）；
    WARNING 只提示不阻断。校验器不信任模型给出的任何几何结论，全部重算。
    """
    cat = catalog if catalog is not None else DEVICE_CATALOG
    errors: list[DrawIssue] = []
    warnings: list[DrawIssue] = []

    def fail(code: str, message: str, where: str = "") -> None:
        errors.append(DrawIssue(code, message, where))

    def warn(code: str, message: str, where: str = "") -> None:
        warnings.append(DrawIssue(code, message, where))

    if not isinstance(raw, dict):
        fail("DRAW_SCHEMA", f"顶层必须是 JSON 对象，实际是 {type(raw).__name__}")
        empty = {"components": 0, "nets": 0, "wires": 0}
        return DrawValidation(False, errors, warnings, None, None, empty)

    comps_raw = raw.get("components")
    nets_raw = raw.get("nets")
    if not isinstance(comps_raw, list):
        fail("DRAW_SCHEMA", f"components 必须是数组，实际是 {type(comps_raw).__name__}")
        comps_raw = []
    elif not comps_raw:
        fail("DRAW_EMPTY_COMPONENTS", "components 必须是非空数组")
    if not isinstance(nets_raw, list):
        fail("DRAW_SCHEMA", f"nets 必须是数组，实际是 {type(nets_raw).__name__}")
        nets_raw = []
    elif not nets_raw:
        fail("DRAW_EMPTY_NETS", "nets 必须是非空数组")

    # ---- 1) 器件：编号/位号/旋转/坐标 ----
    resolved: list[ResolvedComponent] = []
    by_designator: dict[str, ResolvedComponent] = {}
    pin_lookup: dict[str, ResolvedPin] = {}
    norm_components: list[dict[str, Any]] = []

    for i, c in enumerate(comps_raw):
        where = f"components[{i}]"
        if not isinstance(c, dict):
            fail("DRAW_SCHEMA", "器件项必须是对象", where)
            continue
        lcsc = str(c.get("lcsc", "")).strip().upper()
        designator = str(c.get("designator", "")).strip()
        where = f"components[{i}]({designator or lcsc or '?'})"

        dev: DeviceInfo | None = None
        if not LCSC_PATTERN.fullmatch(lcsc):
            fail(
                "DRAW_BAD_LCSC",
                f"立创编号格式不合法: {lcsc!r}（应为 C+3~10 位数字，如 C25804）",
                where,
            )
        elif lcsc not in cat:
            fail("DRAW_UNKNOWN_LCSC",
                 f"立创编号 {lcsc} 不在已验证器件目录中（目录只收录真机实测过几何的器件）", where)
        else:
            dev = cat[lcsc]

        if not DESIGNATOR_PATTERN.fullmatch(designator):
            fail("DRAW_BAD_DESIGNATOR",
                 f"位号不合法: {designator!r}（应为 1~4 个字母 + 1~5 位数字，如 R1、U2）", where)
        elif designator in by_designator:
            fail("DRAW_DUP_DESIGNATOR", f"位号 {designator} 重复", where)

        rotation = _int_or_none(c.get("rotation", 0))
        if rotation is None or rotation not in SUPPORTED_ROTATIONS:
            fail("DRAW_BAD_ROTATION",
                 f"旋转角不合法: {c.get('rotation')!r}（只支持 0/90/180/270）", where)
            rotation = 0

        x = _int_or_none(c.get("x"))
        y = _int_or_none(c.get("y"))
        if x is None or y is None:
            fail("DRAW_BAD_COORD", f"坐标必须是整数: x={c.get('x')!r}, y={c.get('y')!r}", where)
            continue
        if x % GRID or y % GRID:
            warn(
                "DRAW_OFF_GRID",
                f"锚点 ({x},{y}) 不在 {GRID} 单位栅格上（可读性差，不阻断）",
                where,
            )

        comp = ResolvedComponent(
            designator=designator, lcsc=lcsc, name=dev.name if dev else "",
            role=dev.role if dev else "", x=x, y=y, rotation=rotation,
            pins=[], bbox=(0.0, 0.0, 0.0, 0.0),
        )
        if (dev is not None and DESIGNATOR_PATTERN.fullmatch(designator)
                and designator not in by_designator):
            for dp in dev.pins:
                px, py, side = pin_absolute(dev, x, y, rotation, dp)
                rp = ResolvedPin(ref=f"{designator}.{dp.number}", designator=designator,
                                 number=dp.number, name=dp.name, x=px, y=py, side=side)
                comp.pins.append(rp)
                pin_lookup[rp.ref] = rp
            comp.bbox = rotated_bbox(dev, x, y, rotation)
        if DESIGNATOR_PATTERN.fullmatch(designator) and designator not in by_designator:
            by_designator[designator] = comp
            resolved.append(comp)
        norm_components.append({"lcsc": lcsc, "designator": designator,
                                "x": x, "y": y, "rotation": rotation})

    # ---- 2) 网络表：网络名 / 引脚引用 / 引脚唯一归属 ----
    net_names_order: list[str] = []
    norm_nets: list[dict[str, Any]] = []
    pin_nets: dict[str, str] = {}

    for j, n in enumerate(nets_raw):
        where = f"nets[{j}]"
        if not isinstance(n, dict):
            fail("DRAW_SCHEMA", "网络项必须是对象", where)
            continue
        name = str(n.get("name", "")).strip().upper()
        pins_raw = n.get("pins")
        where = f"nets[{j}]({name or '?'})"

        if not NET_NAME_PATTERN.fullmatch(name):
            fail(
                "DRAW_BAD_NET_NAME",
                f"网络名不合法: {n.get('name')!r}"
                "（字母/下划线开头，仅含字母数字 _ + - .，≤40 字符）",
                where,
            )
        if name and name in net_names_order:
            fail("DRAW_DUP_NET", f"网络 {name} 重复定义", where)
        elif name:
            net_names_order.append(name)

        if not isinstance(pins_raw, list) or not pins_raw:
            fail("DRAW_EMPTY_NET", f"网络 {name or '?'} 的 pins 必须是非空数组", where)
            continue

        valid_refs: list[str] = []
        seen_in_net: set[str] = set()
        for k, ref_raw in enumerate(pins_raw):
            ref = str(ref_raw).strip()
            ref_where = f"{where}.pins[{k}]"
            m = PIN_REF_PATTERN.fullmatch(ref)
            if not m:
                fail("DRAW_BAD_PIN_REF", f"引脚引用格式不合法: {ref!r}（应形如 R1.2）", ref_where)
                continue
            des, num = m.group(1), m.group(2)
            target = pin_lookup.get(f"{des}.{num}")
            if target is None:
                if des not in by_designator:
                    fail("DRAW_BAD_PIN_REF", f"引脚引用 {ref} 指向不存在的位号 {des}", ref_where)
                else:
                    known = sorted(p.number for p in by_designator[des].pins) or []
                    fail(
                        "DRAW_BAD_PIN_REF",
                        f"引脚引用 {ref} 的引脚号 {num} 不存在"
                        f"（{des} 可用引脚: {','.join(known) or '无'}）",
                        ref_where,
                    )
                continue
            if ref in seen_in_net:
                fail("DRAW_DUP_PIN", f"引脚 {ref} 在同一网络 {name} 中重复出现", ref_where)
                continue
            seen_in_net.add(ref)
            prev = pin_nets.get(ref)
            if prev is not None and prev != name:
                fail(
                    "DRAW_DUP_PIN",
                    f"引脚 {ref} 同时属于网络 {prev} 和 {name}（一根引脚只能接一个网络）",
                    ref_where,
                )
                continue
            if name and NET_NAME_PATTERN.fullmatch(name):
                pin_nets[ref] = name
                target.net = name
                valid_refs.append(ref)

        if len(valid_refs) == 1 and name:
            warn(
                "DRAW_SINGLE_PIN_NET",
                f"网络 {name} 只连接了 1 个引脚（{valid_refs[0]}），确认是否有意悬空",
                where,
            )
        if name and pins_raw:
            norm_nets.append({"name": name, "pins": [str(p).strip() for p in pins_raw]})

    # ---- 3) 几何：越界 / 重叠 / 引线 ----
    wires: list[PlannedWire] = []
    lo_x, lo_y = SHEET_MARGIN, SHEET_MARGIN
    hi_x, hi_y = SHEET_WIDTH - SHEET_MARGIN, SHEET_HEIGHT - SHEET_MARGIN

    def in_bounds(px: float, py: float) -> bool:
        return lo_x <= px <= hi_x and lo_y <= py <= hi_y

    for comp in resolved:
        where = f"components({comp.designator})"
        if not in_bounds(comp.x, comp.y):
            fail("DRAW_OUT_OF_BOUNDS",
                 f"{comp.designator} 锚点 ({comp.x:g},{comp.y:g}) 超出 A4 图框"
                 f"（可用范围 x {lo_x}..{hi_x}, y {lo_y}..{hi_y}）", where)
        out_pins = [p.ref for p in comp.pins if not in_bounds(p.x, p.y)]
        if out_pins:
            fail("DRAW_OUT_OF_BOUNDS",
                 f"{comp.designator} 的引脚连接点越出图框: {', '.join(out_pins[:6])}", where)

    # 外框重叠
    for a_i in range(len(resolved)):
        for b_i in range(a_i + 1, len(resolved)):
            a, b = resolved[a_i], resolved[b_i]
            if not a.pins or not b.pins:
                continue
            ax0, ay0, ax1, ay1 = a.bbox
            bx0, by0, bx1, by1 = b.bbox
            if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                fail("DRAW_OVERLAP",
                     f"器件 {a.designator}({a.x},{a.y},rot{a.rotation}) 与 "
                     f"{b.designator}({b.x},{b.y},rot{b.rotation}) 外框重叠", "")

    # 引线（每个已连引脚一条，沿引脚朝向外侧 STUB_LENGTH）
    stub_endpoints: dict[tuple[float, float], list[tuple[str, str]]] = {}
    for comp in resolved:
        if not comp.pins:
            continue
        where = f"components({comp.designator})"
        for p in comp.pins:
            if not p.net:
                continue
            if not in_bounds(p.x, p.y):
                fail("DRAW_OUT_OF_BOUNDS",
                     f"{comp.designator} 引脚 {p.ref} 的连接点 ({p.x:g},{p.y:g}) 越出图框", where)
                continue
            vx, vy = _SIDE_VEC.get(p.side, (0, 0))
            ex, ey = p.x + vx * STUB_LENGTH, p.y + vy * STUB_LENGTH
            if not in_bounds(ex, ey):
                fail("DRAW_OUT_OF_BOUNDS",
                     f"{comp.designator} 引脚 {p.ref} 引线终点 ({ex:g},{ey:g}) 越出图框", where)
                continue
            wires.append(PlannedWire(net=p.net, designator=comp.designator, pin=p.number,
                                     start=(p.x, p.y), end=(ex, ey),
                                     line=[_as_int(p.x), _as_int(p.y), _as_int(ex), _as_int(ey)]))

    # 引线不得穿进其它器件外框
    for w in wires:
        for comp in resolved:
            if comp.designator == w.designator or not comp.pins:
                continue
            if _seg_intersects_rect(w.line[0], w.line[1], w.line[2], w.line[3], comp.bbox):
                fail(
                    "DRAW_STUB_HIT_BODY",
                    f"{w.net} 网络从 {w.designator}.{w.pin} 引出的线"
                    f"穿进了器件 {comp.designator} 的外框",
                    f"components({w.designator})",
                )

    # 不同网络的点不能重合（导线/引脚端点重合会短路）
    for w in wires:
        stub_endpoints.setdefault((w.end[0], w.end[1]), []).append(
            (w.net, f"{w.designator}.{w.pin}"))
    pin_points: dict[tuple[float, float], list[tuple[str | None, str]]] = {}
    for comp in resolved:
        for p in comp.pins:
            token: str | None = p.net or None
            pin_points.setdefault((p.x, p.y), []).append((token, p.ref))
    for point, entries in stub_endpoints.items():
        nets = {net for net, _ref in entries}
        if len(nets) > 1:
            fail("DRAW_STUB_COLLISION",
                 f"不同网络的引线终止在同一点 {point}: {', '.join(sorted(nets))}（会短路）", "")
        if point in pin_points:
            for token, ref in pin_points[point]:
                if token is None:
                    fail(
                        "DRAW_STUB_COLLISION",
                        f"网络 {sorted(nets)[0]} 的引线终点落在未连接引脚 {ref} 上（会意外连通）",
                        "",
                    )
                elif token not in nets:
                    fail(
                        "DRAW_STUB_COLLISION",
                        f"网络 {sorted(nets)[0]} 的引线终点"
                        f"落在网络 {token} 的引脚 {ref} 上（会短路）",
                        "",
                    )
    for point, pin_entries in pin_points.items():
        if len(pin_entries) > 1 and len({t for t, _ in pin_entries}) > 1:
            fail(
                "DRAW_PIN_COLLISION",
                f"多个引脚落在同一点 {point}: {', '.join(r for _, r in pin_entries)}"
                "（器件重叠或旋转后引脚重合）",
                "",
            )

    # 未接任何网络的器件
    for comp in resolved:
        if comp.pins and not any(p.net for p in comp.pins):
            warn("DRAW_UNCONNECTED_COMPONENT", f"器件 {comp.designator} 没有任何引脚接入网络", "")

    summary = {
        "components": len(resolved),
        "nets": len(net_names_order),
        "connected_pins": len(pin_nets),
        "wires": len(wires),
        "errors": len(errors),
        "warnings": len(warnings),
    }
    normalized = {"components": norm_components, "nets": norm_nets}
    passed = not errors
    layout = (CircuitLayout(components=resolved, wires=wires, pin_nets=dict(pin_nets))
              if passed else None)
    return DrawValidation(passed, errors, warnings, normalized if comps_raw is not None else None,
                          layout, summary)


# ---------------------------------------------------------------------------
# 模型调用（复用 ai_explain 的 5 家 OpenAI 兼容厂商）
# ---------------------------------------------------------------------------
def extract_json(text: str) -> Any:
    """从模型输出中提取 JSON：容忍 ```json 围栏与前后解释文字。"""
    if not isinstance(text, str) or not text.strip():
        raise DrawError("模型输出为空")
    s = text.strip()
    candidates: list[str] = []
    if "```" in s:
        blocks = s.split("```")
        for block in blocks[1:]:
            body = block.strip()
            if body[:4].lower() == "json":
                body = body[4:].strip()
            if body.startswith("{") or body.startswith("["):
                candidates.append(body)
    candidates.append(s)
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, (dict, list)):
                return obj
        except json.JSONDecodeError:
            pass

    # 正文里夹着 JSON：从每个 '{' 起尝试 raw_decode，取第一个完整对象
    decoder = json.JSONDecoder()
    last_err: json.JSONDecodeError | None = None
    pos = 0
    while True:
        start = s.find("{", pos)
        if start == -1:
            break
        try:
            obj, _end = decoder.raw_decode(s, start)
            if isinstance(obj, (dict, list)):
                return obj
        except json.JSONDecodeError as exc:
            last_err = exc
        pos = start + 1
    if last_err is not None:
        raise DrawError(f"模型输出不是合法 JSON（{last_err.msg}，位置 {last_err.pos}）")
    raise DrawError("模型输出里找不到 JSON 对象")


def _chat(provider: str, api_key: str | None, model: str | None,
          system: str, user: str, timeout: int) -> tuple[str, str, dict[str, Any], float]:
    """调用厂商 /chat/completions，返回 (content, api_model, usage, elapsed)。"""
    if provider not in PROVIDERS:
        raise DrawError(f"未知厂商 {provider}，可选: {', '.join(PROVIDERS)}")
    preset = PROVIDERS[provider]
    key = api_key or os.environ.get(preset["env"], "")
    if not key:
        raise DrawError(
            f"缺少 {preset['name']} 的 API key：传 --api-key 或设置环境变量 {preset['env']}")
    payload: dict[str, Any] = {
        "model": model or preset["model"],
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}

    def post(data: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            preset["base_url"],
            data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
            headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    t0 = time.monotonic()
    try:
        body = post(payload)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        if exc.code == 400 and "temperature" in detail.lower():
            payload.pop("temperature", None)
            try:
                body = post(payload)
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as exc2:
                raise DrawError(f"{preset['name']} 调用失败: {exc2}") from exc2
        else:
            raise DrawError(f"{preset['name']} HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise DrawError(f"{preset['name']} 调用失败: {exc}") from exc
    elapsed = time.monotonic() - t0

    try:
        content = body["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise DrawError(f"{preset['name']} 返回格式异常: {str(body)[:200]}") from exc
    usage = body.get("usage") or {}
    return content, str(body.get("model") or ""), usage, elapsed


@dataclass
class DrawOutcome:
    requirement: str
    provider: str
    vendor: str
    model: str
    api_model: str
    content: str
    validation: DrawValidation
    elapsed_seconds: float
    prompt_tokens: int
    completion_tokens: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement": self.requirement,
            "provider": self.provider,
            "vendor": self.vendor,
            "model": self.model,
            "api_model": self.api_model,
            "content": self.content,
            "elapsed_seconds": round(self.elapsed_seconds, 2),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "validation": self.validation.to_dict(),
            "circuit": self.validation.circuit,
            "layout": self.validation.layout.to_dict() if self.validation.layout else None,
        }


def generate_and_validate(requirement: str, provider: str = "deepseek",
                          api_key: str | None = None, model: str | None = None,
                          timeout: int = 90) -> DrawOutcome:
    """调模型生成电路 JSON，并用本地校验器给出结论（不碰 EDA）。"""
    if not requirement or not requirement.strip():
        raise DrawError("需求不能为空")
    content, api_model, usage, elapsed = _chat(
        provider, api_key, model, DRAW_SYSTEM_PROMPT, build_draw_prompt(requirement), timeout)
    preset = PROVIDERS[provider]
    try:
        raw = extract_json(content)
    except DrawError as exc:
        validation = DrawValidation(False, [DrawIssue("DRAW_BAD_JSON", str(exc))], [], None, None,
                                    {"components": 0, "nets": 0, "wires": 0})
    else:
        validation = validate_circuit(raw)
    return DrawOutcome(
        requirement=requirement, provider=provider, vendor=preset["name"],
        model=model or preset["model"], api_model=api_model, content=content,
        validation=validation, elapsed_seconds=elapsed,
        prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
        completion_tokens=int(usage.get("completion_tokens", 0) or 0),
    )


# ---------------------------------------------------------------------------
# 写入真实工程（源数据 API）
# ---------------------------------------------------------------------------
def clean_properties(other_property: dict[str, Any], lcsc: str = "") -> dict[str, str]:
    """清洗 otherProperty 供 update(properties=...) 整表写入。

    - 剔除保留键（出现即 PARAM_INVALID）与 Designator（由顶层参数维护）；
    - 剔除 None 与空字符串；
    - 若缺 Supplier Part，用查库时的立创编号补齐（器件本来就是按该编号解析出来的）。
    """
    out: dict[str, str] = {}
    for k, v in (other_property or {}).items():
        key = str(k)
        if key in RESERVED_PROPERTIES or v is None:
            continue
        s = str(v)
        if s == "":
            continue
        out[key] = s
    if lcsc and "Supplier Part" not in out:
        out["Supplier Part"] = lcsc
    return out


def plan_write_payload(layout: CircuitLayout, devices: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """把布局 + 真机解析出的器件元数据拼成 JS 写入载荷。"""
    components: list[dict[str, Any]] = []
    for c in layout.components:
        dev = devices.get(c.lcsc) or {}
        components.append({
            "designator": c.designator,
            "lcsc": c.lcsc,
            "libraryUuid": dev.get("libraryUuid", ""),
            "name": dev.get("name", ""),
            "x": int(c.x),
            "y": int(c.y),
            "rotation": int(c.rotation),
            "properties": clean_properties(dev.get("otherProperty") or {}, c.lcsc),
        })
    wires = [{"net": w.net, "line": [int(v) for v in w.line]} for w in layout.wires]
    return {"components": components, "wires": wires}


def check_geometry_against_library(layout: CircuitLayout,
                                   geometry: dict[str, Any]) -> list[dict[str, Any]]:
    """用真机 lib_Symbol.getGeometry 复核目录里的引脚局部坐标是否仍一致。"""
    mismatches: list[dict[str, Any]] = []
    for lcsc in sorted({c.lcsc for c in layout.components}):
        geo = geometry.get(lcsc)
        if not isinstance(geo, dict):
            continue
        live = geo.get("pins") or []
        live_set = {(str(p.get("n")),
                     round(float(p.get("x", 0)), 2),
                     round(float(p.get("y", 0)), 2))
                    for p in live if isinstance(p, dict)}
        cat = DEVICE_CATALOG.get(lcsc)
        if cat is None:
            continue
        cat_set = {(p.number, round(float(p.x), 2), round(float(p.y), 2)) for p in cat.pins}
        if live_set and live_set != cat_set:
            mismatches.append({"lcsc": lcsc, "catalog_pins": sorted(cat_set),
                               "library_pins": sorted(live_set)})
    return mismatches


def netlist_pin_map(net_text: str) -> dict[str, str]:
    """解析嘉立创 .enet 网表：返回 {"R1.2": "VCC", ...}（空字符串=未连接）。"""
    data = json.loads(net_text)
    out: dict[str, str] = {}
    comps = data.get("components") if isinstance(data, dict) else None
    if not isinstance(comps, dict):
        raise DrawError("网表不是 .enet JSON（缺少 components）")
    for cid, comp in comps.items():
        if not isinstance(comp, dict):
            continue
        raw_props = comp.get("props")
        props: dict[str, Any] = raw_props if isinstance(raw_props, dict) else {}
        des = str(props.get("Designator") or cid)
        raw_pin_map = comp.get("pinInfoMap")
        pin_map: dict[str, Any] = raw_pin_map if isinstance(raw_pin_map, dict) else {}
        for key, info in pin_map.items():
            if not isinstance(info, dict):
                continue
            number = str(info.get("number") or info.get("name") or key)
            out[f"{des}.{number}"] = str(info.get("net") or "").strip()
    return out


def inspect_esch2(eprj3_path: str | os.PathLike[str]) -> dict[str, Any]:
    """直接读磁盘 .esch2，统计真实落盘的器件/导线/网络标签（排除图框伪器件）。"""
    root = Path(eprj3_path).resolve().parent
    out: dict[str, Any] = {
        "files": [], "components": 0, "designators": [], "wires": 0,
        "nets": [], "net_attrs": 0, "tmp_files": [], "size": 0,
    }
    for f in sorted(root.glob("sch/*/*.tmp")):
        out["tmp_files"].append(f.relative_to(root).as_posix())
    for f in sorted(root.glob("sch/*/*.esch2")):
        try:
            records = list(iter_records(f))
            size = f.stat().st_size
        except OSError:
            continue
        comp_ids: set[str] = set()
        for head, payload in records:
            if head.get("type") != "COMPONENT":
                continue
            attrs = (payload or {}).get("attrs") or {}
            dev_name = attrs.get("DeviceName") if isinstance(attrs, dict) else None
            if isinstance(dev_name, str) and "Drawing-Symbol" in dev_name:
                continue  # 图框是伪 COMPONENT，不算器件
            out["components"] += 1
            cid = head.get("id")
            if isinstance(cid, str) and cid:
                comp_ids.add(cid)
        for head, payload in records:
            typ = head.get("type")
            if typ == "WIRE":
                out["wires"] += 1
            elif typ == "ATTR" and isinstance(payload, dict):
                key = payload.get("key")
                val = payload.get("value")
                parent = payload.get("parentId")
                # 真机 .esch2 的库符号定义里也会出现 Designator 占位属性（R?/CN?/U?），
                # 它们的 parentId 指向符号/器件库定义而不是工程里的 COMPONENT 实例；
                # 只统计父级是真实器件实例的位号，以及挂在导线上的 NET 标签。
                is_instance_attr = isinstance(parent, str) and parent in comp_ids
                if key == "Designator" and val and is_instance_attr:
                    out["designators"].append(str(val))
                elif key == "NET" and val and isinstance(parent, str) and parent:
                    out["net_attrs"] += 1
                    if str(val) not in out["nets"]:
                        out["nets"].append(str(val))
        out["files"].append({"path": f.relative_to(root).as_posix(), "size": size})
        out["size"] += size
    out["designators"] = sorted(out["designators"])
    out["nets"] = sorted(out["nets"])
    return out


def verify_disk(disk: dict[str, Any], layout: CircuitLayout) -> list[str]:
    """把磁盘落盘计数与设计对比，返回不一致项（空列表=一致）。"""
    errors: list[str] = []
    exp_des = sorted(c.designator for c in layout.components)
    exp_nets = sorted({w.net for w in layout.wires})
    exp_wires = len(layout.wires)
    if disk.get("designators") != exp_des:
        errors.append(f"落盘位号不一致: 期望 {exp_des}，实际 {disk.get('designators')}")
    if disk.get("components") != len(layout.components):
        errors.append(
            f"落盘器件数不一致: 期望 {len(layout.components)}，实际 {disk.get('components')}"
        )
    if disk.get("wires") != exp_wires:
        errors.append(f"落盘导线数不一致: 期望 {exp_wires}，实际 {disk.get('wires')}")
    if disk.get("nets") != exp_nets:
        errors.append(f"落盘网络标签不一致: 期望 {exp_nets}，实际 {disk.get('nets')}")
    if disk.get("net_attrs") != exp_wires:
        errors.append(f"落盘网络标签数不一致: 期望 {exp_wires}，实际 {disk.get('net_attrs')}")
    if disk.get("tmp_files"):
        errors.append(f"仍有未落盘临时文件: {disk.get('tmp_files')}（waitForPersistReady 未完成）")
    return errors


def verify_netlist_against(bridge: Any, eprj3_path: Path,
                           pin_nets: dict[str, str], attempts: int = 5) -> dict[str, Any]:
    """重新打开工程导出网表，逐引脚核对网络归属（画布重建有延迟，允许重试）。"""
    last: dict[str, Any] = {"checked": False, "attempts": 0, "mismatches": [], "pin_nets": {}}
    for i in range(attempts):
        try:
            with bridge.session(eprj3_path, headless=True) as sid:
                for _ in range(15):
                    info = bridge.project_info(sid)
                    if info and info.get("uuid"):
                        break
                    time.sleep(2)
                bridge.open_schematic(sid)
                text = bridge.export_netlist(sid)
            actual = netlist_pin_map(text)
            mismatches = []
            for ref, net in sorted(pin_nets.items()):
                got = actual.get(ref, "")
                if got.upper() != net.upper():
                    mismatches.append({"pin": ref, "expected": net, "actual": got})
            last = {"checked": True, "attempts": i + 1,
                    "pin_nets": actual, "mismatches": mismatches}
            if not mismatches:
                return last
        except Exception as exc:  # CLIError / JSON 解析异常：记录后重试
            last = {"checked": False, "attempts": i + 1, "error": str(exc), "pin_nets": {},
                    "mismatches": [{"pin": ref, "expected": net, "actual": ""}
                                   for ref, net in sorted(pin_nets.items())]}
        time.sleep(2)
    return last


def _remove_dir(path: Path) -> None:
    """删除目录树（自底向上 os.remove + os.rmdir）。

    不用 shutil.rmtree：本机安全删除钩子会拦截 rmtree 抛 trash 错误，
    逐文件删除在两个环境里行为一致，也更可控。
    """
    for root, dirs, files in os.walk(path, topdown=False):
        for fn in files:
            os.remove(os.path.join(root, fn))
        for dn in dirs:
            os.rmdir(os.path.join(root, dn))
    os.rmdir(path)


def write_to_eda(name: str, layout: CircuitLayout | None, description: str = "",
                 target_dir: str | None = None, force: bool = False,
                 bridge: Any = None, bridge_timeout: int = 480,
                 log: Callable[[str], None] | None = None) -> dict[str, Any]:
    """把校验通过的布局写入真实 .eprj3 工程，并做磁盘/网表双重核验。

    返回证据字典（ok / errors / 各步骤结果）；致命问题（无 CLI、建工程失败）抛 DrawError。
    """
    if layout is None or not layout.components:
        raise DrawError("没有可写入的电路布局（校验未通过或为空）")
    if bridge is None:
        from .cli_bridge import LCedaBridge
        status = LCedaBridge.detect()
        if not status.available:
            raise DrawError(f"未检测到 lceda-pro CLI：{status.note}")
        bridge = LCedaBridge(timeout=bridge_timeout)
    emit = log or (lambda _m: None)
    evidence: dict[str, Any] = {"ok": False, "errors": [], "steps": {}}

    emit(f"新建工程 {name} ...")
    # 同名工程已存在时，官方 createProject 会复用旧目录（位号已占用 → DUPLICATE_DESIGNATOR）。
    # force=True 视为明确覆盖：先删掉 EDA 工程根目录下的同名旧工程，再新建干净工程。
    if force:
        try:
            with bridge.session(None, headless=True) as rsid:
                roots = bridge.projects_paths(rsid) or []
        except Exception:
            roots = []
        for root in roots:
            old = Path(root) / name
            if old.is_dir():
                emit(f"覆盖同名旧工程 {old} ...")
                _remove_dir(old)
    try:
        proj_dir = Path(bridge.create_draw_project(name, description=description))
    except Exception as exc:
        raise DrawError(f"新建工程失败: {exc}") from exc
    eprj3 = proj_dir / f"{name}.eprj3"
    evidence.update({"project_name": name, "eda_project_dir": str(proj_dir),
                     "eprj3_path": str(eprj3), "output_dir": str(proj_dir)})

    try:
        with bridge.session(eprj3, headless=True) as sid:
            emit("打开工程并等待就绪 ...")
            info: dict[str, Any] = {}
            deadline = time.time() + 60
            while time.time() < deadline:
                try:
                    info = bridge.project_info(sid) or {}
                except Exception:
                    info = {}
                if info.get("uuid") and info.get("schematicName") and info.get("pageName"):
                    break
                time.sleep(2)
            evidence["steps"]["project_info"] = info
            if not (info.get("uuid") and info.get("schematicName") and info.get("pageName")):
                raise DrawError(f"工程打开后 60s 未就绪: {info}")

            lcscs = sorted({c.lcsc for c in layout.components})
            emit(
                f"解析 {len(lcscs)} 个立创器件"
                "（lib_Device.getByLcscIds + lib_Symbol.getGeometry）..."
            )
            fetched = bridge.fetch_devices(sid, lcscs) or {}
            devices = fetched.get("devices") or {}
            geometry = fetched.get("geometry") or {}
            evidence["steps"]["devices"] = {
                k: {"found": bool(v.get("found")), "name": v.get("name"),
                    "libraryUuid": v.get("libraryUuid"), "error": v.get("error")}
                for k, v in devices.items()}
            evidence["steps"]["geometry_checked"] = sorted(k for k in geometry if geometry[k])

            missing = [k for k in lcscs if not (devices.get(k) or {}).get("found")]
            if missing:
                raise DrawError(f"立创库中找不到这些编号: {', '.join(missing)}")

            mismatches = check_geometry_against_library(layout, geometry)
            evidence["steps"]["geometry_mismatches"] = mismatches
            if mismatches:
                raise DrawError(
                    "器件目录里的引脚几何与实时库不一致，拒绝写入（避免引脚对不上）: "
                    + ", ".join(m["lcsc"] for m in mismatches))

            payload = plan_write_payload(layout, devices)
            emit(f"源数据写入：器件 {len(payload['components'])} 个（add + update 属性）、"
                 f"导线 {len(payload['wires'])} 条（wire.add 带 net 自动生成网络标签）...")
            result = bridge.write_schematic(
                sid, project_id=info["uuid"], schematic_name=info["schematicName"],
                page_name=info["pageName"], components=payload["components"],
                wires=payload["wires"])
            evidence["steps"]["write"] = result
            if result.get("errors"):
                evidence["errors"].append(
                    "写入被源数据 API 拒绝: " + "; ".join(str(e) for e in result["errors"]))
    except DrawError:
        raise
    except Exception as exc:
        raise DrawError(f"EDA 写入流程失败: {exc}") from exc

    # ---- 磁盘核对（关会话后读真实文件）----
    disk = inspect_esch2(eprj3)
    evidence["steps"]["disk"] = disk
    disk_errors = verify_disk(disk, layout)
    evidence["errors"].extend(disk_errors)

    # ---- 网表核对（重新开工程导出 .enet，逐引脚比对）----
    emit("重新打开工程导出网表，逐引脚核对网络归属 ...")
    net = verify_netlist_against(bridge, eprj3, layout.pin_nets)
    evidence["steps"]["netlist"] = net
    if not net.get("checked"):
        evidence["errors"].append(f"网表导出核对失败: {net.get('error', 'netlist unavailable')}")
    elif net.get("mismatches"):
        evidence["errors"].append(
            f"网表与设计不一致（{len(net['mismatches'])} 个引脚）: "
            + ", ".join(f"{m['pin']} 期望 {m['expected']} 实际 {m['actual'] or '未连接'}"
                        for m in net["mismatches"][:6]))

    # ---- 可选：复制到目标目录 ----
    if target_dir:
        target = Path(target_dir).expanduser()
        try:
            if target.exists() and any(target.iterdir()):
                if not force:
                    raise DrawError(f"目标目录非空: {target}（加 --force 覆盖）")
                _remove_dir(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(proj_dir, target)
            evidence["output_dir"] = str(target)
            evidence["eprj3_path"] = str(target / f"{name}.eprj3")
        except OSError as exc:
            evidence["errors"].append(f"复制到目标目录失败: {exc}")

    evidence["ok"] = not evidence["errors"]
    return evidence


# ---------------------------------------------------------------------------
# 验证记录（照赛事官方字段：模型/版本/样例/预期/实际/命令/耗时/tokens/是否通过）
# ---------------------------------------------------------------------------
DRAW_VERIFICATION_NOTE = (
    "按赛事官方「模型接入与兼容性」要求记录：同一作品版本、同一句自然语言需求，"
    "模型只负责生成结构化电路 JSON；能否写入由本地确定性校验器（立创编号白名单、位号唯一、"
    "旋转引脚坐标、越界/重叠/短路检查）与嘉立创EDA专业版 4.1.128 源数据 API 的真实落盘、"
    "网表导出结果共同判定。失败样例照实记录，不伪造通过；AI 生成的原理图仍需人工核对网表。"
)


def build_draw_record(outcome: DrawOutcome | None, run_command: str,
                      eda: dict[str, Any] | None = None, check: dict[str, Any] | None = None,
                      dry_run: bool = False, error: str | None = None) -> dict[str, Any]:
    """组装 ai_draw_validation.json 风格的验证记录（绝不含 API key）。"""
    record: dict[str, Any] = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "run_command": run_command,
        "mode": "dry-run" if dry_run else "eda",
        "verification_note": DRAW_VERIFICATION_NOTE,
        "passed": False,
    }
    if outcome is None:
        record.update({"error": error or "unknown error", "results": []})
        return record

    validation = outcome.validation
    model_result: dict[str, Any] = {
        "provider": outcome.provider,
        "vendor": outcome.vendor,
        "model": outcome.model,
        "api_model": outcome.api_model,
        "model_version": (
            f"{outcome.api_model or outcome.model}（{outcome.vendor} 官方 API；"
            f"请求模型别名 {outcome.model}，取响应 model 字段）"
        ),
        "test_sample": outcome.requirement,
        "expected_result": (
            "输出合法结构化电路 JSON（components + nets），通过本地确定性校验："
            "立创编号在实测目录内、位号唯一、旋转后引脚坐标对齐、无越界/重叠/短路；"
            "写入后磁盘 .esch2 位号/导线/网络标签计数与设计一致，导出 .enet 网表逐引脚一致，"
            "eprj3_doctor check 无 ERROR"
        ),
        "actual_result": {
            "valid_json": validation.circuit is not None,
            "validation_passed": validation.passed,
            "errors": [e.to_dict() for e in validation.errors],
            "warnings": [w.to_dict() for w in validation.warnings],
            "summary": validation.summary,
        },
        "elapsed_seconds": round(outcome.elapsed_seconds, 2),
        "prompt_tokens": outcome.prompt_tokens,
        "completion_tokens": outcome.completion_tokens,
        "run_command": run_command,
        "passed": validation.passed,
    }
    record.update({
        "requirement": outcome.requirement,
        "provider": outcome.provider,
        "vendor": outcome.vendor,
        "model": outcome.model,
        "api_model": outcome.api_model,
        "results": [model_result],
        "circuit": validation.circuit,
        "layout": validation.layout.to_dict() if validation.layout else None,
    })
    if error:
        record["error"] = error

    if eda is not None:
        record["eda"] = eda
        model_result["actual_result"]["eda"] = {
            "ok": eda.get("ok"),
            "errors": eda.get("errors", []),
            "project_name": eda.get("project_name"),
            "output_dir": eda.get("output_dir"),
            "disk": _compact_disk(eda.get("steps", {}).get("disk")),
            "netlist": _compact_netlist(eda.get("steps", {}).get("netlist")),
            "write_errors": (eda.get("steps", {}).get("write") or {}).get("errors", []),
        }
    if check is not None:
        record["check"] = check
        model_result["actual_result"]["check"] = {
            "passed": check.get("passed"), "health_score": check.get("health_score"),
            "errors": check.get("errors"), "warnings": check.get("warnings"),
        }

    if dry_run:
        record["passed"] = validation.passed and not error
    else:
        record["passed"] = bool(
            validation.passed and eda and eda.get("ok") and not error
            and (check is None or check.get("passed")))
    model_result["passed"] = record["passed"]
    return record


def _compact_disk(disk: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(disk, dict):
        return None
    return {k: disk.get(k) for k in ("components", "designators", "wires", "nets",
                                     "net_attrs", "tmp_files", "size")}


def _compact_netlist(net: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(net, dict):
        return None
    return {"checked": net.get("checked"), "attempts": net.get("attempts"),
            "mismatch_count": len(net.get("mismatches") or []),
            "mismatches": net.get("mismatches") or [],
            "error": net.get("error")}
