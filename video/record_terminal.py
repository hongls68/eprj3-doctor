# -*- coding: utf-8 -*-
"""真实终端录屏：启动 demo_session.bat，放大控制台字体并置顶，用 ffmpeg gdigrab 录制。

产物: video/terminal_raw.mp4 + video/stage_times.txt
用法: python video/record_terminal.py
随后运行 python video/make_minimal_video.py 生成极简/裸奔版并输出 docs/demo-real-terminal.mp4
"""
import ctypes
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAT = os.path.join(ROOT, "video", "demo_session.bat")
OUT = os.path.join(ROOT, "video", "terminal_raw.mp4")
DONE_FLAG = os.path.join(ROOT, "done.flag")
STAGE_FILE = os.path.join(ROOT, "video", "stage_times.txt")
FFMPEG = os.path.expandvars(
    r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-9.1-full_build\bin\ffmpeg.exe")
if not os.path.exists(FFMPEG):
    FFMPEG = os.path.expandvars(r"%APPDATA%\bilibili\ffmpeg\ffmpeg.exe")
WINDOW_TITLE = "EPRJ3-DOCTOR-DEMO"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class CONSOLE_FONT_INFOEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("nFont", ctypes.c_ulong),
        ("dwFontSize", ctypes.c_ushort * 2),  # COORD (X, Y) in pixels
        ("FontFamily", ctypes.c_uint),
        ("FontWeight", ctypes.c_uint),
        ("FaceName", ctypes.c_wchar * 32),
    ]


def set_console_font(hwnd, size_px=40):
    """给新开的控制台进程设置大字号，保证 1080p 成片中每一行都清晰可读。"""
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    kernel32.FreeConsole()
    attached = False
    for _ in range(20):
        if kernel32.AttachConsole(pid.value):
            attached = True
            break
        time.sleep(0.25)
    if not attached:
        print("字体设置：AttachConsole 失败，沿用系统默认字号", flush=True)
        return
    try:
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        font = CONSOLE_FONT_INFOEX()
        font.cbSize = ctypes.sizeof(CONSOLE_FONT_INFOEX)
        font.nFont = 0
        font.dwFontSize[0] = int(size_px * 0.55)
        font.dwFontSize[1] = size_px
        font.FontFamily = 0x36  # FF_MODERN
        font.FontWeight = 400  # FW_NORMAL
        font.FaceName = "Consolas"
        ok = kernel32.SetCurrentConsoleFontEx(handle, False, ctypes.byref(font))
        print("字体设置：Consolas %dpx -> %s" % (size_px, bool(ok)), flush=True)
    finally:
        kernel32.FreeConsole()


def find_window(substr: str):
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if substr.lower() in buf.value.lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found


def bring_to_front(hwnd):
    # 固定窗口到 1400x800 而不是最大化到 4K，字在 1080p 成片里更大更清楚
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.SetWindowPos(hwnd, ctypes.c_void_p(0), 0, 0, 1400, 800,
                        0x0004)  # SWP_NOZORDER
    user32.BringWindowToTop(hwnd)
    # 置顶（防止被其他窗口盖住）；TOPMOST 必须传 64 位的 -1
    user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0,
                        0x0001 | 0x0002 | 0x0010)  # TOPMOST|NOMOVE|NOSIZE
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


def main():
    for p in (DONE_FLAG, STAGE_FILE, OUT):
        if os.path.exists(p):
            os.remove(p)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)

    subprocess.Popen(["cmd", "/k", BAT], creationflags=0x00000010)  # CREATE_NEW_CONSOLE

    hwnd = None
    for i in range(40):
        wins = find_window(WINDOW_TITLE) or find_window("demo_session")
        if wins:
            hwnd = wins[0]
            print("found window: %s" % hex(hwnd), flush=True)
            break
        time.sleep(0.5)
    if hwnd is None:
        print("未找到终端窗口（标题含 %s 或 demo_session）" % WINDOW_TITLE,
              file=sys.stderr, flush=True)
        sys.exit(1)
    time.sleep(1.5)
    bring_to_front(hwnd)
    print("终端窗口已置顶:", hex(hwnd), flush=True)

    with open(os.path.join(ROOT, "video", "record_meta.txt"), "w", encoding="utf-8") as fh:
        fh.write(str(int(time.time())) + "\n")

    rec = subprocess.Popen(
        [FFMPEG, "-y", "-f", "gdigrab", "-framerate", "12",
         "-draw_mouse", "0", "-offset_x", "0", "-offset_y", "0",
         "-video_size", "1400x800", "-i", "desktop",
         "-vf", "scale=1920:1080:flags=lanczos",
         "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-pix_fmt", "yuv420p", OUT],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    print("开始录屏 ->", OUT, flush=True)
    t0 = time.time()
    while time.time() - t0 < 420:
        if os.path.exists(DONE_FLAG):
            print("done.flag seen at t=%ds" % int(time.time() - t0), flush=True)
            break
        if int(time.time() - t0) % 15 == 0:
            print("recording... t=%ds" % int(time.time() - t0), flush=True)
        if int(time.time() - t0) % 3 == 0:
            bring_to_front(hwnd)
        time.sleep(1)
    time.sleep(1.5)

    try:
        rec.stdin.write(b"q")
        rec.stdin.flush()
        rec.wait(timeout=15)
    except Exception:
        rec.terminate()

    for w in find_window(WINDOW_TITLE) + find_window("demo_session"):
        user32.PostMessageW(w, 0x0010, 0, 0)  # WM_CLOSE
    print("录制完成:", OUT, os.path.getsize(OUT), "bytes", flush=True)


if __name__ == "__main__":
    main()
