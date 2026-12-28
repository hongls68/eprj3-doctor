"""重录「测试与 CI」那一段真实终端：把 89 cases 换成仓库现状的 93。

背景
    2026-12-25 录的 video/terminal_embedded.mp4 里，第 6 镜的标题行写的是
    "89 cases"（当时 tests/ 下确实是 89 个用例）。之后补了 4 个测试到 93，
    但那段录屏没法 P 回去——它是一整段连续的真实终端画面。
    成片 docs/demo-real-terminal.mp4 与 README 都写 93，只有视频里的字数对不上，
    这是目前交付物里最后一处数字不一致。

做法
    不去伪造 89→93 的像素，而是**真的再跑一遍**：开一个可见控制台，按
    video/demo_session.bat 第 [6/6] 镜的原始命令行跑 unittest（本次 93 例，
    真实耗时约 81s），用 gdigrab 录下来，再裁出「标题 6s + 汇总 5s」
    共 11s 的成片段（1920x1080，顶部 156px 留黑给发布片叠加层）。

产物
    video/terminal_93.mp4   1920x1080 成片段，供 make_launch_video.py 第 ⑦ 镜使用
    video/terminal_93_raw.mp4  82s 原始录屏（已 gitignore，仅本地留存）

用法
    python video/record_terminal_93.py          # 录 + 裁（会占用桌面）
    python video/record_terminal_93.py --cut    # 只按已有 raw 重新裁，不动桌面
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "video", "terminal_93.mp4")
RAW = os.path.join(ROOT, "video", "terminal_93_raw.mp4")
DONE_FLAG = os.path.join(ROOT, "flag_93.done")
BAT = os.path.join(ROOT, "video", "demo_test93.bat")

# 成片段的两个时间窗（秒）：开头是 "93 cases" 标题，结尾是 "Ran 93 tests ... OK"。
# 这两个起点是对着录好的 raw 逐秒扫出来的，改命令输出格式后要重新核对。
HEAD_FROM, HEAD_LEN = 1.0, 6.0
TAIL_FROM, TAIL_LEN = 77.0, 6.0

FFMPEG_CANDIDATES = (
    r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\ffmpeg-*\bin\ffmpeg.exe",
    r"%APPDATA%\bilibili\ffmpeg\ffmpeg.exe",
)


def find_ffmpeg() -> str:
    import glob

    for pat in FFMPEG_CANDIDATES:
        hits = glob.glob(os.path.expandvars(pat))
        if hits:
            return hits[0]
    raise SystemExit("没找到 ffmpeg")


WINDOW_TITLE = "EPRJ3-DOCTOR-93"
WIN_W, WIN_H = 1400, 800      # 与旧素材同样的录制窗口尺寸
SCREEN_W, SCREEN_H = 1920, 1080

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class CONSOLE_FONT_INFOEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("nFont", ctypes.c_ulong),
        ("dwFontSize", ctypes.c_ushort * 2),
        ("FontFamily", ctypes.c_uint),
        ("FontWeight", ctypes.c_uint),
        ("FaceName", ctypes.c_wchar * 32),
    ]


def set_console_font(hwnd, size_px=40):
    """大字号控制台：1080p 成片里每一行都清晰可读（与旧录屏一致）。"""
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    kernel32.FreeConsole()
    ok = False
    for _ in range(20):
        if kernel32.AttachConsole(pid.value):
            ok = True
            break
        time.sleep(0.25)
    if not ok:
        print("字体设置：AttachConsole 失败", flush=True)
        return
    try:
        handle = kernel32.GetStdHandle(-11)
        font = CONSOLE_FONT_INFOEX()
        font.cbSize = ctypes.sizeof(CONSOLE_FONT_INFOEX)
        font.nFont = 0
        font.dwFontSize[0] = int(size_px * 0.55)
        font.dwFontSize[1] = size_px
        font.FontFamily = 0x36
        font.FontWeight = 400
        font.FaceName = "Consolas"
        done = kernel32.SetCurrentConsoleFontEx(handle, False, ctypes.byref(font))
        print(f"字体设置：Consolas {size_px}px -> {bool(done)}", flush=True)
    finally:
        kernel32.FreeConsole()


def find_window(substr: str):
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if substr.lower() in buf.value.lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found


def pin(hwnd):
    """固定到左上角 1400x800 并置顶，与旧录屏一致。"""
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, ctypes.c_void_p(0), 0, 0, WIN_W, WIN_H, 0x0004)
    user32.BringWindowToTop(hwnd)
    user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    my_tid = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(my_tid, fg_tid, True)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    user32.AttachThreadInput(my_tid, fg_tid, False)
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)


def cut(ffmpeg: str) -> int:
    """把 82s 原始录屏裁成「标题 6s + 汇总 5s」的 11s 成片段。

    发布片那个循环是 crop=1920:924:0:156 —— 它会从第 156 行往下取 924 行，
    这里就先在顶部补 156px 黑边，两边约定一起对齐，贴进产品窗口时不会错位。
    """
    if not os.path.exists(RAW):
        print("缺少原始录屏", RAW, file=sys.stderr)
        return 1
    fc = (
        "[0:v]crop=1920:996:0:84,scale=1920:924,setsar=1[a];"
        "[1:v]crop=1920:996:0:84,scale=1920:924,setsar=1[b];"
        "[a][b]concat=n=2:v=1:a=0[c];"
        "[c]pad=1920:1080:0:156:black[out]"
    )
    cmd = [
        ffmpeg, "-y", "-v", "error",
        "-ss", str(HEAD_FROM), "-t", str(HEAD_LEN), "-i", RAW,
        "-ss", str(TAIL_FROM), "-t", str(TAIL_LEN), "-i", RAW,
        "-filter_complex", fc,
        "-map", "[out]", "-r", "12",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", OUT,
    ]
    r = subprocess.run(cmd)
    if r.returncode != 0:
        print("裁切失败", file=sys.stderr)
        return 1
    print("成片段:", OUT, os.path.getsize(OUT), "bytes", flush=True)
    return 0


def main() -> int:
    ffmpeg = find_ffmpeg()
    if "--cut" in sys.argv:
        return cut(ffmpeg)

    for p in (DONE_FLAG, RAW, OUT):
        if os.path.exists(p):
            os.remove(p)

    subprocess.Popen(["cmd", "/k", BAT], creationflags=0x00000010)
    hwnd = None
    for _ in range(40):
        wins = find_window(WINDOW_TITLE) or find_window("demo_test93")
        if wins:
            hwnd = wins[0]
            break
        time.sleep(0.5)
    if hwnd is None:
        print("未找到终端窗口", file=sys.stderr)
        return 1
    time.sleep(1.2)
    pin(hwnd)
    set_console_font(hwnd, 40)
    pin(hwnd)
    print("窗口就绪:", hex(hwnd), flush=True)

    # 录制：先按 1400x800 抓桌面，再放大到 1080p（与旧素材同规格）
    rec = subprocess.Popen(
        [ffmpeg, "-y", "-f", "gdigrab", "-framerate", "12",
         "-draw_mouse", "0", "-offset_x", "0", "-offset_y", "0",
         "-video_size", f"{WIN_W}x{WIN_H}", "-i", "desktop",
         "-vf", f"scale={SCREEN_W}:{SCREEN_H}:flags=lanczos",
         "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", RAW],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    print("开始录屏 ->", RAW, flush=True)
    t0 = time.time()
    while time.time() - t0 < 420:
        if os.path.exists(DONE_FLAG):
            print(f"done at t={int(time.time() - t0)}s", flush=True)
            break
        if int(time.time() - t0) % 3 == 0:
            pin(hwnd)
        time.sleep(1)
    time.sleep(1.0)

    try:
        rec.stdin.write(b"q")
        rec.stdin.flush()
        rec.wait(timeout=20)
    except Exception:
        rec.terminate()
    for w in find_window(WINDOW_TITLE) + find_window("demo_test93"):
        user32.PostMessageW(w, 0x0010, 0, 0)
    print("录制完成:", RAW, os.path.getsize(RAW), "bytes", flush=True)
    return cut(ffmpeg)


if __name__ == "__main__":
    sys.exit(main())
