# -*- coding: utf-8 -*-
"""高端质感重制：深炭黑磨砂 + 香槟金 + 思源宋体 + 大留白 + 细金线。

从已录好的真实终端成片反推，只替换片头片尾与阶段标题条；
不重录终端（保留已验证的 DeepSeek AI 解读与 live 真实导出两段）。
所有数字均来自真实产物，不写死假指标。

用法:
    python video/make_premium_video.py --preview   # 只出样帧供确认
    python video/make_premium_video.py             # 出完整成片
"""
import argparse
import glob
import json
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO = os.path.join(ROOT, "video")
DOCS = os.path.join(ROOT, "docs")
OUT = os.path.join(DOCS, "demo-real-terminal.mp4")
EMBEDDED = os.path.join(VIDEO, "terminal_embedded.mp4")
INTRO_SEC = 5.0
OUTRO_SEC = 6.0

_candidates = glob.glob(
    os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"
        r"\Gyan.FFmpeg*\ffmpeg-*\bin\ffmpeg.exe"
    )
)
FFMPEG = _candidates[0] if _candidates else os.path.expandvars(
    r"%APPDATA%\bilibili\ffmpeg\ffmpeg.exe"
)

W, H = 1920, 1080
BAR_H = 156
F_SERIF = r"C:\Windows\Fonts\NotoSerifSC-VF.ttf"   # 思源宋体：高级感主标题
F_SANS = r"C:\Windows\Fonts\Deng.ttf"              # 等线：正文
F_LIGHT = r"C:\Windows\Fonts\segoeuil.ttf"         # Segoe UI Light：英文/数字
F_MONO = r"C:\Windows\Fonts\consola.ttf"

# 低饱和高端配色
INK = (11, 14, 19)          # 深炭黑底
INK2 = (18, 23, 31)         # 轻微渐变
GOLD = (201, 168, 106)      # 香槟金
GOLD_DIM = (128, 108, 74)   # 暗金（细线）
WHITE = (236, 239, 244)     # 冷白
GRAY = (122, 134, 148)      # 辅助灰
TERM_BG = (11, 11, 11)      # 终端真实背景色，用于无字遮盖

# 旧模板标题条窗口（相对 terminal_embedded.mp4 起点），实测扫描得出
STAGES = [
    (0.00, 4.75, "00", "版本与入口"),
    (5.00, 9.08, "01", "安装自检"),
    (12.00, 16.00, "02", "异常处理 · 坏 BOM 工程"),
    (20.00, 24.00, "03", "AI 解读 · DeepSeek 修复清单"),
    (37.00, 41.00, "04", "真实工程 · 官方四层板 294 器件"),
    (85.00, 89.00, "05", "CLI 真实导出"),
    (187.00, 191.00, "06", "测试与 CI 验证"),
]


def font(path, size):
    return ImageFont.truetype(path, size)


def background():
    """深炭黑 + 极细腻纵向渐变，无网格无装饰。"""
    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img)
    for y in range(H):
        k = y / H
        c = tuple(int(a + (b - a) * k) for a, b in zip(INK, INK2))
        d.line([(0, y), (W, y)], fill=c)
    return img


def cover(path, kind):
    img = background()
    d = ImageDraw.Draw(img)
    M = 128  # 边距，大留白

    # 顶部细金线 + 话题小字
    d.line([(M, 96), (M + 88, 96)], fill=GOLD, width=2)
    d.text((M + 108, 82), "#嘉立创EDA AI生态热身赛  ·  工具生态赛道",
           font=font(F_SANS, 24), fill=GOLD_DIM)

    if kind == "intro":
        d.text((M, 360), "eprj3-doctor", font=font(F_LIGHT, 116), fill=WHITE)
        d.line([(M, 520), (M + 120, 520)], fill=GOLD, width=3)
        d.text((M, 566), "下单前，先给 .eprj3 工程做次体检",
               font=font(F_SERIF, 54), fill=WHITE)
        d.text((M, 654), "坏 BOM 自动拦截   ·   CLI 真实导出   ·   AI 修复建议",
               font=font(F_SANS, 28), fill=GRAY)
    else:
        d.text((M, 360), "实测完成 · 开源交付", font=font(F_SERIF, 92), fill=WHITE)
        d.line([(M, 510), (M + 120, 510)], fill=GOLD, width=3)
        d.text((M, 556), "从静态体检，到真实 CLI 导出，再到 AI 修复闭环",
               font=font(F_SANS, 34), fill=GRAY)
        d.text((M, 618), "全程真实运行，无 mock、无预设结果",
               font=font(F_SANS, 28), fill=GRAY)

    # 底部：细金线 + 仓库地址
    d.line([(M, 920), (W - M, 920)], fill=GOLD_DIM, width=1)
    d.text((M, 948), "github.com/hongls68/eprj3-doctor",
           font=font(F_MONO, 26), fill=GOLD)
    d.text((W - M - 300, 952), "Apache-2.0  ·  Open Source",
           font=font(F_LIGHT, 24), fill=GRAY)
    img.save(path)


def bar(path, num, title):
    """阶段标题条：完全盖住旧模板条，深炭黑底 + 香槟金序号 + 细金线 + 宋体标题。"""
    img = Image.new("RGBA", (W, BAR_H), (*INK, 255))
    d = ImageDraw.Draw(img)
    M = 128
    d.text((M, 46), num, font=font(F_LIGHT, 56), fill=GOLD)
    d.line([(M + 96, 42), (M + 96, 114)], fill=GOLD_DIM, width=2)
    d.text((M + 128, 50), title, font=font(F_SERIF, 48), fill=WHITE)
    d.line([(M, BAR_H - 2), (W - M, BAR_H - 2)], fill=GOLD_DIM, width=1)
    img.save(path)


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true", help="只出样帧供确认")
    args = ap.parse_args()

    intro = os.path.join(VIDEO, "prem_intro.png")
    outro = os.path.join(VIDEO, "prem_outro.png")
    cover(intro, "intro")
    cover(outro, "outro")
    b0 = os.path.join(VIDEO, "prem_bar_2.png")
    bar(b0, "02", STAGES[2][3])
    if args.preview:
        print("样帧:", intro, outro, b0)
        return

    if not os.path.exists(EMBEDDED):
        raise SystemExit("缺少 video/terminal_embedded.mp4")

    bars = []
    for i, (a, b, num, title) in enumerate(STAGES):
        p = os.path.join(VIDEO, "prem_bar_%d.png" % i)
        bar(p, num, title)
        bars.append((p, max(0.0, a - 0.25), b + 0.25))

    intro_mp4 = os.path.join(VIDEO, "prem_intro.mp4")
    outro_mp4 = os.path.join(VIDEO, "prem_outro.mp4")
    base_in = [FFMPEG, "-y", "-loop", "1", "-framerate", "12"]
    base_out = ["-vf", "format=yuv420p", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    run(base_in + ["-t", str(INTRO_SEC), "-i", intro] + base_out + [intro_mp4])
    run(base_in + ["-t", str(OUTRO_SEC), "-i", outro] + base_out + [outro_mp4])

    labeled = os.path.join(VIDEO, "prem_labeled.mp4")
    cmd = [FFMPEG, "-y", "-i", EMBEDDED]
    for p, _, _ in bars:
        cmd += ["-i", p]
    filters = []
    prev = "0:v"
    for i, (_, a, b) in enumerate(bars, start=1):
        nxt = "v%d" % i
        filters.append(
            f"[{prev}][{i}:v]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[{nxt}]"
        )
        prev = nxt
    cmd += ["-filter_complex", ";".join(filters), "-map", f"[{prev}]",
            "-r", "12", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", labeled]
    run(cmd)

    concat = os.path.join(VIDEO, "prem_concat.txt")
    with open(concat, "w", encoding="utf-8") as fh:
        for p in (intro_mp4, labeled, outro_mp4):
            fh.write(f"file '{p.replace(chr(92), '/')}'\n")
    run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", concat,
         "-c", "copy", OUT])
    print("高端成片:", OUT, os.path.getsize(OUT), "bytes", flush=True)


if __name__ == "__main__":
    main()
