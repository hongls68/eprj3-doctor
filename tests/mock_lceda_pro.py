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

SID = "mock-session-0001"


def envelope(ok: bool, value=None, error: dict | None = None) -> dict:
    env: dict = {"ok": ok, "value": value, "logs": [], "durationMs": 1}
    if error is not None:
        env["error"] = error
    return env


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
        else:
            value = {"echo": code[:80]}

        print(json.dumps(envelope(True, value)))
        return 0

    print(json.dumps(envelope(False, error={"code": "UNKNOWN", "message": f"unknown sub: {sub}"})))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
