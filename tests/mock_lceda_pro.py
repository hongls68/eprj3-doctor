#!/usr/bin/env python3
"""Mock lceda-pro CLI —— 严格按官方 JSON envelope 契约模拟。

用途：在没有安装嘉立创EDA专业版的机器上，验证 eprj3_doctor.cli_bridge
的完整调用链（doctor / open / invoke --code-file / session close）是否正确。

它不是真的 EDA，只是把入参记录下来、按脚本内容返回对应的假数据。
分支识别依据 eprj3-doctor JS 模板里的唯一标记注释（eprj3-*）。
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

SID = "mock-session-0001"

# draw 写入链路的 mock 状态文件：只有显式设置 MOCK_DRAW_DIR 时才落盘，
# 用来在进程之间共享"已创建的工程 / 已解析的器件 / 已写入的数据"。
# 不设置时 draw 分支返回确定性的假数据，不碰文件系统。
def _draw_state_path() -> Path | None:
    base = os.environ.get("MOCK_DRAW_DIR")
    if not base:
        return None
    p = Path(base)
    p.mkdir(parents=True, exist_ok=True)
    return p / "state.json"


def _load_draw_state() -> dict:
    path = _draw_state_path()
    if path is None or not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_draw_state(state: dict) -> None:
    path = _draw_state_path()
    if path is not None:
        path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


# mock 器件库：够覆盖测试电路的若干器件（引脚几何与真机目录一致）
_MOCK_DEVICES = {
    "C25804": {"name": "0603WAF1002T5E", "libraryUuid": "0819f05c000000000000000000000001",
               "symbol": {"uuid": "e23085a8f904493eb2ce369cbc1b267c", "libraryUuid": "0819f05c000000000000000000000001"},
               "footprintName": None,
               "otherProperty": {"LCSC Part Name": "厚膜电阻 10kΩ ±1% 100mW", "Supplier Part": "C25804",
                                 "Manufacturer": "UNI-ROYAL(厚声)", "Manufacturer Part": "0603WAF1002T5E",
                                 "Supplier Footprint": "0603", "Add into BOM": "yes", "Convert to PCB": "yes",
                                 "Symbol": "e23085a8f904493eb2ce369cbc1b267c", "Designator": "R?",
                                 "Footprint": "50b4943912284dab97752312e589e9e2", "Type": "厚膜电阻",
                                 "Value": "10kΩ", "Tolerance": "±1%", "Name": "={Value}"}},
    "C14663": {"name": "CC0603KRX7R9BB104", "libraryUuid": "0819f05c000000000000000000000001",
               "symbol": {"uuid": "061a2c80f904493eb2ce369cbc1b267c", "libraryUuid": "0819f05c000000000000000000000001"},
               "footprintName": None,
               "otherProperty": {"LCSC Part Name": "100nF ±10% 50V", "Supplier Part": "C14663",
                                 "Footprint": "aa11", "Designator": "C?", "Value": "100nF"}},
    "C2908600": {"name": "XH-2A", "libraryUuid": "0819f05c000000000000000000000001",
                 "symbol": {"uuid": "971b4cb6f904493eb2ce369cbc1b267c", "libraryUuid": "0819f05c000000000000000000000001"},
                 "footprintName": None,
                 "otherProperty": {"LCSC Part Name": "1x2P 间距:2.5mm 直插 系列:XH", "Supplier Part": "C2908600",
                                   "Footprint": "bb22", "Designator": "J?", "Name": "={Manufacturer Part}"}},
    "C2286": {"name": "KT-0603R", "libraryUuid": "0819f05c000000000000000000000001",
              "symbol": {"uuid": "bcddfae8744546fc94f42ec3b23dc337", "libraryUuid": "0819f05c000000000000000000000001"},
              "footprintName": None,
              "otherProperty": {"LCSC Part Name": "0603 红灯 高亮", "Supplier Part": "C2286",
                                "Footprint": "cc33", "Designator": "LED?", "Name": "={Manufacturer Part}"}},
}

_MOCK_GEOMETRY = {
    "C25804": [{"n": "2", "nm": "2", "x": 20, "y": 0, "side": "right"},
               {"n": "1", "nm": "1", "x": -20, "y": 0, "side": "left"}],
    "C14663": [{"n": "1", "nm": "1", "x": -20, "y": 0, "side": "left"},
               {"n": "2", "nm": "2", "x": 20, "y": 0, "side": "right"}],
    "C2908600": [{"n": "1", "nm": "1", "x": -20, "y": 5, "side": "left"},
                 {"n": "2", "nm": "2", "x": -20, "y": -5, "side": "left"}],
    "C2286": [{"n": "2", "nm": "K", "x": -20, "y": 0, "side": "left"},
              {"n": "1", "nm": "A", "x": 20, "y": 0, "side": "right"}],
}


def envelope(ok: bool, value=None, error: dict | None = None) -> dict:
    env: dict = {"ok": ok, "value": value, "logs": [], "durationMs": 1}
    if error is not None:
        env["error"] = error
    return env


# ---------------------------------------------------------------------------
# draw 分支：模拟新建工程 / 解析器件 / 源数据写入 / 落盘（文件级）
# ---------------------------------------------------------------------------
def _extract_json_after(code: str, marker: str) -> object:
    """从 JS 模板里取 marker 后面紧跟的 JSON 字面量。"""
    idx = code.find(marker)
    if idx < 0:
        return None
    text = code[idx + len(marker):].lstrip()
    try:
        obj, _end = json.JSONDecoder().raw_decode(text)
        return obj
    except json.JSONDecodeError:
        return None


def _mock_projects_dir(state: dict) -> tuple[str, bool]:
    """返回 (工程根目录, 是否隔离目录)。

    优先级：state.projectsDir → env MOCK_DRAW_PROJECTS → MOCK_DRAW_DIR/projects。
    没有任何隔离设置时回退到真机默认路径，但**只返回路径字符串、绝不落盘**，
    避免测试污染用户真实的 LCEDA-Pro/projects 目录。
    """
    base = state.get("projectsDir")
    if base:
        return str(base), True
    base = os.environ.get("MOCK_DRAW_PROJECTS")
    if base:
        return base, True
    md = os.environ.get("MOCK_DRAW_DIR")
    if md:
        return str(Path(md) / "projects"), True
    return str(Path.home() / "Documents" / "LCEDA-Pro" / "projects"), False


def _mock_draw_create(code: str) -> dict:
    state = _load_draw_state()
    # 模板： const name = "xxx"; const desc = "yyy";
    name = ""
    marker = "const name = "
    idx = code.find(marker)
    if idx >= 0:
        try:
            name, _ = json.JSONDecoder().raw_decode(code[idx + len(marker):].lstrip())
        except json.JSONDecodeError:
            name = ""
    base, isolated = _mock_projects_dir(state)
    if isolated:
        state["projectsDir"] = base
    projects = [base]
    if name and isolated:
        proj_dir = Path(base) / name
        proj_dir.mkdir(parents=True, exist_ok=True)
        (proj_dir / f"{name}.eprj3").write_text(
            json.dumps({"name": name, "format": "folder", "profile": {}}, ensure_ascii=False),
            encoding="utf-8")
        # 初始空白原理图（真实落盘文件由 write 步骤补齐）
        (proj_dir / "sch" / "Schematic1").mkdir(parents=True, exist_ok=True)
        (proj_dir / "sch" / "Schematic1" / "P1.esch2").write_text(
            json.dumps({"type": "DOCHEAD", "id": "doc"}) + "||{}|\n", encoding="utf-8")
        state["currentProject"] = name
        state["written"] = None
    _save_draw_state(state)
    return {"created": True, "uuid": "mock-proj-uuid-0001", "error": None, "projects": projects}


def _mock_draw_devices(code: str) -> dict:
    ids = _extract_json_after(code, "const ids = ") or []
    devices: dict = {}
    geometry: dict = {}
    for cid in ids:
        cid = str(cid).upper()
        d = _MOCK_DEVICES.get(cid)
        if not d:
            devices[cid] = {"found": False}
            continue
        devices[cid] = {"found": True, **d}
        pins = _MOCK_GEOMETRY.get(cid)
        if pins:
            geometry[cid] = {"pins": pins, "bodyBBox": None, "fullBBox": None}
    return {"devices": devices, "geometry": geometry}


def _mock_draw_write(code: str) -> dict:
    payload = _extract_json_after(code, "const P = ") or {}
    state = _load_draw_state()
    name = state.get("currentProject")
    base = state.get("projectsDir")
    steps: dict = {"components": [], "wires": [], "persist": None}
    errors: list[str] = []
    for i, c in enumerate(payload.get("components") or []):
        des = c.get("designator", "")
        # 模拟真实约束：properties 里出现保留键 → PARAM_INVALID（整次拒绝）
        bad = [k for k in (c.get("properties") or {})
               if k in ("Symbol", "Device", "Footprint", "Unique ID", "Designator")]
        if bad:
            errors.append(f"update {des}: PARAM_INVALID reserved {bad}")
            steps["components"].append({"designator": des, "added": True, "updated": False,
                                        "error": {"code": "PARAM_INVALID", "message": str(bad)}})
            continue
        if "Supplier Part" not in (c.get("properties") or {}):
            # 模拟 add 后属性为 null 且未 update 补齐：落盘没有立创编号
            errors.append(f"update {des}: missing Supplier Part")
            steps["components"].append({"designator": des, "added": True, "updated": False,
                                        "error": {"code": "MISSING_LCSC", "message": "Supplier Part"}})
            continue
        steps["components"].append({"designator": des, "added": True, "updated": True,
                                    "primitiveId": f"mock-c-{i}"})
    if not errors:
        for i, w in enumerate(payload.get("wires") or []):
            steps["wires"].append({"net": w.get("net", ""), "ok": True,
                                   "primitiveId": f"mock-w-{i}", "returnedNet": w.get("net", "")})
    steps["persist"] = {"waitedMs": 5, "pendingDocs": []}
    if errors:
        return {"ok": False, "errors": errors, "steps": steps}

    # 把写入结果落盘成 mock 的 .esch2 / .enet，供磁盘与网表核验
    md_dir = _draw_state_path()
    if md_dir is not None and name:
        proj_dir = Path(base or ".") / name
        sch = proj_dir / "sch" / "Schematic1" / "P1.esch2"
        sch.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        state_net: dict[str, str] = {}
        for c in payload.get("components") or []:
            des = c.get("designator", "")
            lines.append(json.dumps({"type": "COMPONENT", "id": f"mock-{des}"}) + "||" +
                         json.dumps({"partId": f"{c.get('name', '')}.1", "x": c.get("x"),
                                     "y": c.get("y"), "rotation": c.get("rotation", 0),
                                     "attrs": {}}, ensure_ascii=False) + "|")
            lines.append(json.dumps({"type": "ATTR", "id": f"mock-d-{des}"}) + "||" +
                         json.dumps({"parentId": f"mock-{des}", "key": "Designator", "value": des},
                                    ensure_ascii=False) + "|")
            lines.append(json.dumps({"type": "ATTR", "id": f"mock-s-{des}"}) + "||" +
                         json.dumps({"parentId": f"mock-{des}", "key": "Supplier Part",
                                     "value": c.get("properties", {}).get("Supplier Part", "")},
                                    ensure_ascii=False) + "|")
            for p in _MOCK_GEOMETRY.get(c.get("lcsc", ""), []):
                state_net.setdefault(f"{des}.{p['n']}", "")
        for w in payload.get("wires") or []:
            wid = f"mock-w-{len(lines)}"
            lines.append(json.dumps({"type": "WIRE", "id": wid}) + "||" +
                         json.dumps({"groupId": "", "locked": False}, ensure_ascii=False) + "|")
            lines.append(json.dumps({"type": "ATTR", "id": f"mock-n-{len(lines)}"}) + "||" +
                         json.dumps({"parentId": wid, "key": "NET", "value": w.get("net", ""),
                                     "x": w.get("line", [0, 0])[2], "y": w.get("line", [0, 0])[3]},
                                    ensure_ascii=False) + "|")
            # 导线起点/终点命中的引脚归入该网络
            x1, y1, x2, y2 = (w.get("line") or [0, 0, 0, 0])[:4]
            for c in payload.get("components") or []:
                des = c.get("designator", "")
                cx, cy, rot = c.get("x", 0), c.get("y", 0), c.get("rotation", 0)
                for p in _MOCK_GEOMETRY.get(c.get("lcsc", ""), []):
                    dx, dy = p["x"], p["y"]
                    if rot == 90:
                        dx, dy = -dy, dx
                    elif rot == 180:
                        dx, dy = -dx, -dy
                    elif rot == 270:
                        dx, dy = dy, -dx
                    px, py = cx + dx, cy + dy
                    if (px, py) in ((x1, y1), (x2, y2)):
                        state_net[f"{des}.{p['n']}"] = w.get("net", "")
        sch.write_text("\n".join(lines) + "\n", encoding="utf-8")
        state["net_pins"] = state_net
        _save_draw_state(state)
    return {"ok": True, "errors": [], "steps": steps}


def main() -> int:
    argv = sys.argv[1:]
    if not argv:
        print(json.dumps(envelope(False, error={"code": "NO_ARGS", "message": "no args"})))
        return 1

    sub = argv[0]

    if sub == "doctor":
        print(json.dumps(envelope(True, {
            "endpoint": "mockEndpoint", "connected": True,
            "bridgeVersion": "mock-4.1.128", "versionMatch": True,
            "resultChannel": "mock",
        })))
        return 0

    if sub == "open":
        print(json.dumps(envelope(True, {
            "sessionId": SID, "renderId": 1, "path": "", "headless": True,
        })))
        return 0

    if sub == "session":
        # session list / close --session X --destroy
        if len(argv) >= 2 and argv[1] == "close":
            print(json.dumps(envelope(True, {})))
            return 0
        if len(argv) >= 2 and argv[1] == "list":
            print(json.dumps(envelope(True, [])))
            return 0

    if sub == "invoke":
        # --session <id> [--code <...> | --code-file -] [--args ...] [--timeout ...]
        code = ""
        if "--code" in argv:
            code = argv[argv.index("--code") + 1]
        elif "--code-file" in argv:
            # '-' 表示从 stdin 读
            if argv[argv.index("--code-file") + 1] == "-":
                code = sys.stdin.read()
            else:
                path = argv[argv.index("--code-file") + 1]
                with open(path, encoding="utf-8") as fh:
                    code = fh.read()

        not_logged_in = os.environ.get("MOCK_NOT_LOGGED_IN") == "1"

        # 依据脚本里的唯一标记注释返回对应假数据（顺序：先特异后泛化）
        if "eprj3-state-probe" in code:
            if not_logged_in:
                # 模拟完全离线/未登录：工程树不加载
                value = {
                    "ready": None, "hasProject": False, "hasWorkspace": False,
                    "loaded": False, "mode": "offline", "loggedIn": False,
                    "username": "LCSC", "projectName": None,
                }
            else:
                value = {
                    "ready": "ready", "hasProject": True, "hasWorkspace": True,
                    "loaded": True, "mode": "half_offline", "loggedIn": False,
                    "username": "LCSC", "projectName": "mock-project",
                }
        elif "eprj3-open-sch" in code:
            value = {"opened": "mock-page-uuid@mock-proj", "projectName": "mock-project",
                     "pcbUuid": "mock-pcb-uuid"}
        elif "eprj3-open-pcb" in code:
            value = {"opened": "mock-pcb-uuid@mock-proj"}
        elif "eprj3-bom-xlsx" in code:
            payload = b"No.\tQuantity\tComment\n1\t1\tmock\n"
            value = {"base64": base64.b64encode(payload).decode("ascii"),
                     "size": len(payload), "name": "BOM.xlsx"}
        elif "eprj3-bom-csv" in code:
            value = {
                "bomText": (
                    "No.\tQuantity\tComment\tDesignator\tFootprint\tSupplier Part\n"
                    "1\t1\t10k\tR1\tR0402\tC25742\n"
                    "2\t1\t1k\tR2\tR0402\tC25804\n"
                    "3\t1\t100nF\tC1\tC0402\tC14663\n"
                    "4\t1\tMCU\tU1\tQFN-32\tC2916772\n"
                ),
                "size": 123,
            }
        elif "eprj3-netlist" in code:
            state = _load_draw_state()
            net_pins = state.get("net_pins")
            if net_pins:
                # 走了 draw 写入链路：按写入结果导出 .enet（逐引脚网络归属）
                comps = {}
                for ref, net in net_pins.items():
                    des, _, num = ref.partition(".")
                    cid = f"gge_{des}"
                    comp = comps.setdefault(cid, {"props": {"Designator": des}, "pinInfoMap": {}})
                    comp["pinInfoMap"][str(num)] = {"number": str(num), "net": net}
                value = {"netText": json.dumps(
                    {"version": "2.0.0", "projectId": "mock-proj-uuid-0001", "components": comps},
                    ensure_ascii=False), "name": "NET.enet", "size": 1}
            else:
                value = {
                    "netText": "[GND]\nU1-GND C1-2 R2-2\n[3V3]\nU1-VDD C1-1 R1-1\n"
                               "[LED_ANODE]\nR1-2 U1-PA0\n",
                    "name": "NET.enet",
                    "size": 88,
                }
        elif "eprj3-pcb-drc" in code:
            value = {"passed": True, "categoryCount": 0, "detail": []}
        elif "eprj3-sch-drc" in code:
            value = {"passed": True, "violationCount": 0, "violations": []}
        elif "eprj3-draw-paths" in code:
            state = _load_draw_state()
            base = state.get("projectsDir")
            if base:
                value = {"projects": [base]}
            else:
                value = {"projects": [str(Path.home() / "Documents" / "LCEDA-Pro" / "projects")]}
        elif "eprj3-draw-create" in code:
            value = _mock_draw_create(code)
        elif "eprj3-draw-info" in code:
            state = _load_draw_state()
            value = {"ready": "ready", "uuid": "mock-proj-uuid-0001",
                     "friendlyName": state.get("currentProject") or "mock-project",
                     "schematicName": "Schematic1", "pageName": "P1", "complete": True}
        elif "eprj3-draw-devices" in code:
            value = _mock_draw_devices(code)
        elif "eprj3-draw-write" in code:
            value = _mock_draw_write(code)
        else:
            value = {"echo": code[:80]}

        print(json.dumps(envelope(True, value)))
        return 0

    print(json.dumps(envelope(False, error={"code": "UNKNOWN", "message": f"unknown sub: {sub}"})))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
