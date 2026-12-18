#!/usr/bin/env python3
"""把真实命令输出渲染成演示视频 MP4。

纯 Python + Pillow 逐帧绘制"终端画面"（命令打字机动画 + 真实输出逐行显现），
再用 ffmpeg 编码为 H.264 MP4。视频里的每一条命令和每一行输出都来自
video/captures/*.txt（真实运行的捕获），不是编造的。

运行：python video/make_video.py
依赖：Pillow（已有）+ ffmpeg（winget 安装，脚本自动定位）
输出：video/eprj3-doctor-demo.mp4
"""
from __future__ import annotations

import glob
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
VIDEO = ROOT / "video"
CAP = VIDEO / "captures"
FRAMES = VIDEO / "_frames"
OUT = VIDEO / "eprj3-doctor-demo.mp4"

W, H = 1280, 720
FPS = 24

# 配色
BG = (18, 22, 30)
TITLE_BG = (12, 16, 24)
BAR = (45, 52, 64)
GREEN = (80, 220, 160)
WHITE = (225, 232, 240)
GREY = (140, 152, 168)
RED = (255, 110, 110)
ORANGE = (255, 185, 90)
CMD_BG = (28, 34, 44)

TOPIC = "#嘉立创EDA AI生态热身赛"


def font(size: int, mono: bool = False, bold: bool = False) -> ImageFont.FreeTypeFont:
    if mono:
        for p in ("C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/consolab.ttf"):
            if Path(p).exists():
                return ImageFont.truetype(p, size)
    candidates = (
        ["C:/Windows/Fonts/msyhbd.ttc"] if bold else []
    ) + ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"]
    for p in candidates:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    hits = glob.glob(
        str(Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
            / "Gyan.FFmpeg_*/*/bin/ffmpeg.exe")
    )
    if hits:
        return hits[0]
    raise SystemExit("未找到 ffmpeg，请先 winget install Gyan.FFmpeg")


def color_for_line(line: str) -> tuple[int, int, int]:
    if "✗" in line or "ERROR" in line or "未通过" in line or "BOM_" in line or "INT_" in line or "NET_" in line:
        return RED
    if "✗" in line or "!" in line or "WARNING" in line:
        return ORANGE
    if "通过" in line or "OK" in line or "健康分" in line or "passed" in line.lower():
        return GREEN
    return WHITE


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def draw_terminal(lines: list[str], visible_chars: int, title: str) -> Image.Image:
    """绘制一帧终端画面：title 为顶部标签，lines 为已捕获的真实行。"""
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # 顶栏
    d.rectangle([0, 0, W, 52], fill=BAR)
    d.text((24, 12), f"eprj3-doctor  |  {title}", font=font(22, bold=True), fill=WHITE)
    # 三个圆点
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([W - 90 + i * 26, 18, W - 72 + i * 26, 36], fill=c)

    f_mono = font(19, mono=True)
    f_cjk = font(19)  # 微软雅黑：含中文字形，终端报告正文用
    left, top = 28, 74
    y = top
    remaining = visible_chars
    for line in lines:
        if remaining <= 0:
            break
        show = line[:remaining]
        remaining -= len(line)
        c = color_for_line(line)
        if line.startswith("$"):
            # 命令行用高亮背景 + 等宽字体（命令为纯 ASCII）
            d.rectangle([left - 8, y - 3, W - 28, y + 25], fill=CMD_BG)
            d.text((left, y), show, font=font(19, mono=True, bold=True), fill=GREEN)
        else:
            # 含中文的行用雅黑，纯 ASCII 行用等宽，避免方块乱码
            f = f_cjk if has_cjk(show) else f_mono
            d.text((left, y), show, font=f, fill=c)
        y += 27
        if y > H - 40:
            break
    # 底部话题
    d.text((24, H - 34), TOPIC, font=font(18), fill=GREY)
    return img


def draw_title(subtitle: str, idx: int, total: int) -> Image.Image:
    img = Image.new("RGB", (W, H), TITLE_BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, H // 2 - 90, W, H // 2 - 84], fill=GREEN)
    d.text((W // 2, H // 2 - 150), "eprj3-doctor", font=font(72, bold=True), fill=WHITE, anchor="mm")
    d.text((W // 2, H // 2 - 40), subtitle, font=font(34), fill=GREEN, anchor="mm")
    d.text((W // 2, H // 2 + 60), TOPIC, font=font(26), fill=GREY, anchor="mm")
    d.text((W // 2, H - 50), f"{idx} / {total}", font=font(20), fill=GREY, anchor="mm")
    return img


def main() -> None:
    ff = find_ffmpeg()
    FRAMES.mkdir(exist_ok=True)
    # 清理旧帧
    for f in FRAMES.glob("*.png"):
        f.unlink()

    # 视频段落：标题 + 各真实输出
    segments = [
        ("title", "嘉立创EDA 工程体检助手"),
        ("real", "真实工程：294 器件解析"),
        ("selftest", "安装自检"),
        ("bad", "核心场景：体检坏工程"),
        ("probe", "真实接入 EDA CLI"),
        ("broken", "异常处理：损坏工程"),
        ("tests", "工程规范：测试全通过"),
        ("title", "下单前，先给工程做次体检"),
    ]

    frame_no = 0
    for si, (kind, label) in enumerate(segments):
        if kind == "title":
            img = draw_title(label, si // 2 + 1, 4)
            for _ in range(FPS * 3):  # 3 秒
                img.save(FRAMES / f"{frame_no:06d}.png")
                frame_no += 1
            continue

        text = (CAP / f"{kind}.txt").read_text(encoding="utf-8")
        lines = text.splitlines()
        total_chars = sum(len(l) for l in lines)
        # 打字机：每秒约 320 字符
        chars_per_frame = max(1, total_chars // (FPS * 4))
        shown = 0
        hold = 0
        while shown < total_chars or hold < FPS * 3:
            if shown < total_chars:
                shown = min(total_chars, shown + chars_per_frame)
            else:
                hold += 1
            img = draw_terminal(lines, shown, label)
            img.save(FRAMES / f"{frame_no:06d}.png")
            frame_no += 1

    print(f"rendered {frame_no} frames")

    # ffmpeg 编码：图片序列 -> H.264 MP4，yuv420p 保证兼容性
    cmd = [
        ff, "-y", "-framerate", str(FPS),
        "-i", str(FRAMES / "%06d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
        "-movflags", "+faststart", "-r", str(FPS),
        str(OUT),
    ]
    print("encoding:", " ".join(cmd[:6]), "...")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-2000:])
        raise SystemExit("ffmpeg 编码失败")
    print(f"DONE: {OUT}  ({OUT.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
