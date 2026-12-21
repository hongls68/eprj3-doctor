# -*- coding: utf-8 -*-
"""真实终端录屏：启动 demo_session.bat，最大化置顶，用 ffmpeg gdigrab 录制全屏。

产物: docs/demo-real-terminal.mp4
用法: python video/record_terminal.py
"""
import ctypes
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAT = os.path.join(ROOT, "video", "demo_session.bat")
OUT = os.path.join(ROOT, "docs", "demo-real-terminal.mp4")
DONE_FLAG = os.path.join(ROOT, "done.flag")
FFMPEG = os.path.expandvars(
    r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-9.1-full_build\bin\ffmpeg.exe")
WINDOW_TITLE = "EPRJ3-DOCTOR-DEMO"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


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
    user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
    user32.BringWindowToTop(hwnd)
    # 置顶（防止被其他窗口盖住）；TOPMOST 必须传 64 位的 -1
    user32.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0,
                        0x0001 | 0x0002 | 0x0010)  # TOPMOST|NOMOVE|NOSIZE
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return
    # AttachThreadInput 技巧：把本线程附加到前台线程输入队列，
    # 绕过 Windows 的 SetForegroundWindow 前台锁
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    my_tid = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(my_tid, fg_tid, True)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    user32.AttachThreadInput(my_tid, fg_tid, False)
    # 再确认一次，失败就模拟一次 ALT 键按下解锁前台限制
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)


def main():
    if os.path.exists(DONE_FLAG):
        os.remove(DONE_FLAG)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)

    # CREATE_NEW_CONSOLE：cmd /k 直接在新控制台窗口里跑 bat
    subprocess.Popen(
        ["cmd", "/k", BAT],
        creationflags=0x00000010,  # CREATE_NEW_CONSOLE
    )

    # 等窗口出现（标题可能是 EPRJ3-DOCTOR-DEMO 或 bat 路径，双匹配）
    hwnd = None
    for i in range(40):
        wins = find_window(WINDOW_TITLE) or find_window("demo_session")
        if wins:
            hwnd = wins[0]
            print("found window: %s" % hex(hwnd), flush=True)
            break
        if i % 5 == 0:
            print("waiting for window... t=%ds" % (i // 2), flush=True)
        time.sleep(0.5)
    if hwnd is None:
        print("未找到终端窗口（标题含 %s 或 demo_session）" % WINDOW_TITLE,
              file=sys.stderr, flush=True)
        sys.exit(1)
    time.sleep(1.5)
    bring_to_front(hwnd)
    print("终端窗口已置顶:", hex(hwnd))

    # 录屏（gdigrab 全屏）
    if os.path.exists(OUT):
        os.remove(OUT)
    rec = subprocess.Popen(
        [FFMPEG, "-y", "-f", "gdigrab", "-framerate", "10",
         "-i", "desktop", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "23", "-pix_fmt", "yuv420p", OUT],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    print("开始录屏 ->", OUT)

    t0 = time.time()
    while time.time() - t0 < 420:  # 最长 7 分钟（含 live 导出 + 48 测试）
        if os.path.exists(DONE_FLAG):
            print("done.flag seen at t=%ds" % int(time.time() - t0), flush=True)
            break
        if int(time.time() - t0) % 10 == 0:
            print("recording... t=%ds" % int(time.time() - t0), flush=True)
        # 定期抢回前台，防止被遮挡
        if int(time.time() - t0) % 3 == 0:
            bring_to_front(hwnd)
        time.sleep(1)
    time.sleep(2)  # 结尾画面多留 2 秒

    try:
        rec.stdin.write(b"q")
        rec.stdin.flush()
        rec.wait(timeout=15)
    except Exception:
        rec.terminate()

    # 关闭演示终端窗口
    for w in find_window(WINDOW_TITLE) + find_window("demo_session"):
        user32.PostMessageW(w, 0x0010, 0, 0)  # WM_CLOSE
    print("录制完成:", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()