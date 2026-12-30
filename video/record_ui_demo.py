# -*- coding: utf-8 -*-
"""录制可视化工作台的真实演示：选模型 → 生成电路 JSON → 写入真实 EDA 工程。

页面 ?demo=1 会用平滑光标真实点击页面按钮（业务逻辑一字不改，调的是真接口），
并往 video/ui_stage.txt 写阶段时间戳；录制端用这些时间戳精确裁切。
产物：video/terminal_ui.mp4（1920x1080，带 156px 顶边，与发布片模板对齐）

用法：python video/record_ui_demo.py [--cut]
"""
from __future__ import annotations

import ctypes
import glob
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO = os.path.join(ROOT, "video")
RAW = os.path.join(VIDEO, "terminal_ui_raw.mp4")
OUT = os.path.join(VIDEO, "terminal_ui.mp4")
STAGE = os.path.join(VIDEO, "ui_stage.txt")
URL = "http://127.0.0.1:8765/?demo=1"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CAP_W, CAP_H = 2556, 1500
CAP_Y = 30  # 跳过浏览器标题栏，从网页内容顶部开始录

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


def find_ffmpeg() -> str:
    for pat in (r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\ffmpeg-*\bin\ffmpeg.exe",
                r"%APPDATA%\bilibili\ffmpeg\ffmpeg.exe"):
        hits = glob.glob(os.path.expandvars(pat))
        if hits:
            return hits[0]
    raise SystemExit("没找到 ffmpeg")


def find_window(substr: str):
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if substr.lower() in buf.value.lower():
                    found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found


def pin(hwnd, x=0, y=0, w=CAP_W, h=CAP_H + CAP_Y):
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), x, y, w, h, 0x0004 | 0x0040)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)


def stages() -> dict[str, float]:
    if not os.path.isfile(STAGE):
        return {}
    out = {}
    for line in open(STAGE, encoding="utf-8"):
        p = line.strip().split(None, 1)
        if len(p) == 2:
            try:
                out[p[1]] = float(p[0])
            except ValueError:
                pass
    return out


def cut(ffmpeg: str) -> int:
    st = stages()
    if not st or "start" not in st:
        print("缺少阶段时间戳", STAGE, file=sys.stderr)
        return 1
    with open(os.path.join(VIDEO, "rec_ui_start.txt"), encoding="utf-8") as fh:
        rec0 = float(fh.read().strip())
    # 时间戳是绝对 epoch，转成相对录屏起点的秒数
    rel = {k: v - rec0 for k, v in st.items()}
    print("阶段(相对录屏):", {k: round(v, 1) for k, v in rel.items()}, flush=True)
    windows: list[tuple[float, float]] = []
    # 1) 开场 + 选模型
    if "model" in rel:
        windows.append((max(0.0, rel["start"] - 0.2), rel["model"] - rel["start"] + 1.2))
    # 2) 生成电路：点击前后 + 结果 + 原理图
    if "draw_done" in rel and "model" in rel:
        g0 = max(rel["model"] + 1.2, rel["draw_done"] - 7.0)
        windows.append((g0, rel["draw_done"] - g0 + 2.6))
    # 3) 写入工程：取开头 4s + 结尾 5s（中间 EDA 写入耗时略过）
    if "write_done" in rel and "draw_done" in rel:
        w0 = rel["draw_done"] + 2.6
        if rel["write_done"] - w0 > 10:
            windows.append((w0, 4.0))
            windows.append((rel["write_done"] - 4.2, 5.2))
        else:
            windows.append((w0, rel["write_done"] - w0 + 2.0))
    if not windows:
        windows = [(1.0, 6.0)]
    n = len(windows)
    inputs, filters, labels = [], [], []
    for i, (s, d) in enumerate(windows):
        inputs += ["-ss", f"{s:.2f}", "-t", f"{d:.2f}", "-i", RAW]
        filters.append(
            f"[{i}:v]crop={CAP_W}:1438:0:24,scale=1920:1080:flags=lanczos,setsar=1[v{i}]")
        labels.append(f"[v{i}]")
    fc = ";".join(filters) + ";" + "".join(labels) + f"concat=n={n}:v=1:a=0[c];" \
         "[c]pad=1920:1080:0:0:black[out]"
    cmd = [ffmpeg, "-y", "-v", "error", *inputs, "-filter_complex", fc,
           "-map", "[out]", "-r", "12", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "20", "-pix_fmt", "yuv420p", OUT]
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("裁切失败", file=sys.stderr)
        return 1
    print("成片段:", OUT, os.path.getsize(OUT), "bytes", flush=True)
    return 0


def main() -> int:
    ffmpeg = find_ffmpeg()
    if "--cut" in sys.argv:
        return cut(ffmpeg)

    for p in (RAW, STAGE):
        if os.path.exists(p):
            os.remove(p)
    subprocess.run(["taskkill", "/IM", "msedge.exe", "/F"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    with open(os.path.join(VIDEO, "rec_ui_start.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"{time.time():.3f}\n")
    profile = os.path.join(ROOT, ".probe", "edge-ui-profile")
    os.makedirs(profile, exist_ok=True)
    subprocess.Popen([
        EDGE, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
        "--disable-sync", "--disable-background-networking",
        "--disable-features=msEdgeSidebarV2,msEdgeSyncPromo,msEdgeFRE,msEdgeIdentityFRE,msEdgeToast",
        "--hide-crash-restore-bubble",
        f"--window-size={CAP_W},{CAP_H + CAP_Y}", "--window-position=0,0", URL,
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    hwnd = None
    for _ in range(40):
        wins = find_window("eprj3-doctor") or find_window("127.0.0.1")
        if wins:
            hwnd = wins[0]
            break
        time.sleep(0.5)
    if hwnd is None:
        print("未找到浏览器窗口", file=sys.stderr)
        return 1
    time.sleep(0.8)
    pin(hwnd)
    time.sleep(0.4)
    rec = subprocess.Popen(
        [ffmpeg, "-y", "-f", "gdigrab", "-framerate", "12", "-draw_mouse", "0",
         "-offset_x", "0", "-offset_y", str(CAP_Y), "-video_size", f"{CAP_W}x{CAP_H}",
         "-i", "desktop", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", RAW],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("开始录制工作台演示 ->", RAW, flush=True)
    t0 = time.time()
    while time.time() - t0 < 180:
        st = stages()
        if "end" in st:
            print(f"演示结束 at t={time.time() - t0:.1f}s", flush=True)
            break
        if int(time.time() - t0) % 4 == 0:
            pin(hwnd, 0, 0, CAP_W, CAP_H + CAP_Y)
        time.sleep(0.3)
    time.sleep(0.6)
    try:
        rec.stdin.write(b"q")
        rec.stdin.flush()
        rec.wait(timeout=20)
    except Exception:
        rec.terminate()
    print("原始录屏:", RAW, os.path.getsize(RAW), "bytes", flush=True)
    return cut(ffmpeg)


if __name__ == "__main__":
    sys.exit(main())
