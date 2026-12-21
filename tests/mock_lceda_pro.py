#!/usr/bin/env python3
"""Mock lceda-pro CLI —— 严格按官方 JSON envelope 契约模拟。

用途：在没有安装嘉立创EDA专业版的机器上，验证 eprj3_doctor.cli_bridge
的完整调用链（doctor / open / invoke --code-file / session close）是否正确。

它不是真的 EDA，只是把入参记录下来、按脚本内容返回对应的假数据。
"""
from __future__ import annotations

import json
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
            "bridgeVersion": "mock-4.1.118", "versionMatch": True,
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

        # 依据脚本里的 API 调用返回对应假数据
        if "getReadyState" in code:
            # 环境变量 MOCK_NOT_LOGGED_IN=1 模拟"未登录→工程未加载"
            import os
            if os.environ.get("MOCK_NOT_LOGGED_IN") == "1":
                value = {"ready": {}, "hasProject": False,
                         "hasWorkspace": False, "loaded": False}
            else:
                value = {"ready": {"state": "ready"}, "hasProject": True,
                         "hasWorkspace": True, "loaded": True}
        elif "getBomFile" in code:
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
        elif "getNetlistFile" in code:
            value = {
                "netText": "[GND]\nU1-GND C1-2 R2-2\n[3V3]\nU1-VDD C1-1 R1-1\n[LED_ANODE]\nR1-2 U1-PA0\n",
                "name": "NET.net",
                "size": 88,
            }
        elif "sch_Drc.check" in code:
            value = {"passed": True, "violationCount": 0, "violations": []}
        else:
            value = {"echo": code[:80]}

        print(json.dumps(envelope(True, value)))
        return 0

    print(json.dumps(envelope(False, error={"code": "UNKNOWN", "message": f"unknown sub: {sub}"})))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
