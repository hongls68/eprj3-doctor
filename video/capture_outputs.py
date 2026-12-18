#!/usr/bin/env python3
"""捕获真实命令输出，作为演示视频的素材。

在仓库根目录运行：python video/capture_outputs.py
生成 video/captures/*.txt，每行真实命令 + 真实输出。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "video" / "captures"
OUT.mkdir(parents=True, exist_ok=True)

CMDS = {
    "selftest": ["python", "-m", "eprj3_doctor", "selftest"],
    "real": ["python", "-m", "eprj3_doctor", "check", "tests/fixtures/real_project"],
    "bad": ["python", "-m", "eprj3_doctor", "check", "tests/fixtures/bad_bom_project"],
    "good": ["python", "-m", "eprj3_doctor", "check", "tests/fixtures/good_project"],
    "broken": ["python", "-m", "eprj3_doctor", "check", "tests/fixtures/broken_project"],
    "probe": ["python", "-m", "eprj3_doctor", "probe"],
    "tests": ["python", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
}

for name, cmd in CMDS.items():
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    text = (r.stdout or "") + (r.stderr or "")
    if name == "tests":
        text = "\n".join(l for l in text.splitlines()
                         if l.startswith(("Ran", "OK", "FAILED")))
    # 只显示命令的参数部分，去掉 python -m eprj3_doctor 前缀
    shown = " ".join(cmd[3:]) if len(cmd) > 3 and cmd[1] == "-m" else " ".join(cmd)
    header = f"$ python -m eprj3_doctor {shown}" if cmd[1] == "-m" else f"$ {' '.join(cmd)}"
    (OUT / f"{name}.txt").write_text(header + "\n" + text, encoding="utf-8")
    print(f"{name}: {len(text)} chars, rc={r.returncode}")
