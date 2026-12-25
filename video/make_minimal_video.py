# -*- coding: utf-8 -*-
"""极简重制：把已录好的真实终端成片换成朴素画风，去掉模板/AI 味。

不重录终端（保留已验证的 DeepSeek AI 解读与 live 真实导出两段），
只替换片头片尾与阶段标题条：纯深色底 + 单行白字，无网格/卡片/胶囊/装饰线。

输入: docs/demo-real-terminal.mp4（模板版原片，先备份为 video/original_template.mp4）
输出: docs/demo-real-terminal.mp4（极简版）
用法: python video/make_minimal_video.py
"""
import glob
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO = os.path.join(ROOT, "video")
DOCS = os.path.join(ROOT, "docs")
OUT = os.path.join(DOCS, "demo-real-terminal.mp4")
EMBEDDED = os.path.join(VIDEO, "terminal_embedded.mp4")
INTRO_SEC = 4.0
OUTRO_SEC = 5.0
SHOW_STAGE_BARS = False  # False = 纯终端裸奔，零阶段标题条（赛事重功能核验，不要求剪辑）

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
FONT_RG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BD = r"C:\Windows\Fonts\msyhbd.ttc"
BG = (11, 15, 20)       # 接近终端黑，过渡自然
WHITE = (238, 242, 246)
MUTED = (138, 150, 162)

# 从模板版实测扫描出的旧标题条窗口（相对 terminal_embedded.mp4 起点）
# 每个窗口用不透明极简条完全盖住旧的双色大标题，前后各放宽 0.25s
STAGES = [
    (0.00, 4.75, "开场 · 版本与入口"),
    (5.00, 9.08, "① 安装自检"),
    (12.00, 16.00, "② 异常处理：坏 BOM 工程"),
    (20.00, 24.00, "③ AI 解读：DeepSeek 修复清单"),
    (37.00, 41.00, "④ 真实工程：官方四层板 294 器件"),
    (85.00, 89.00, "⑤ CLI 真实导出"),
    (187.00, 191.00, "⑥ 测试与 CI 验证"),
]


def font(path, size):
    return ImageFont.truetype(path, size)


def make_cover(path, kind):
    """极简片头/片尾：纯深色底 + 标题 + 一行副标题 + 仓库地址，无装饰。"""
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((110, 88), "#嘉立创EDA AI生态热身赛 · 工具生态赛道",
           font=font(FONT_RG, 30), fill=MUTED)
    if kind == "intro":
        d.text((110, 430), "eprj3-doctor", font=font(FONT_BD, 96), fill=WHITE)
        d.text((114, 560), "下单前，先给 .eprj3 工程做次体检",
               font=font(FONT_RG, 44), fill=MUTED)
    else:
        d.text((110, 430), "实测完成 · 开源交付", font=font(FONT_BD, 88), fill=WHITE)
        d.text((114, 560), "静态体检 → CLI 真实导出 → AI 修复闭环，全程真实运行",
               font=font(FONT_RG, 40), fill=MUTED)
    d.text((114, 940), "github.com/hongls68/eprj3-doctor",
           font=font(FONT_RG, 30), fill=MUTED)
    img.save(path)


TERM_BG = (11, 11, 11)  # 终端真实背景色，用于无字遮盖，与终端融为一体


def make_bar(path, title=None):
    """不透明条：完全盖住烧录的旧模板条。title=None 时用终端黑纯色遮盖（裸奔）。"""
    color = TERM_BG if title is None else BG
    img = Image.new("RGBA", (W, BAR_H), (*color, 255))
    if title is not None:
        d = ImageDraw.Draw(img)
        d.text((64, 50), title, font=font(FONT_RG, 46), fill=(*WHITE, 255))
    img.save(path)


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    if not os.path.exists(EMBEDDED):
        raise SystemExit("缺少 video/terminal_embedded.mp4，请先从原片切出中间段")
    # 无论裸奔还是极简，都需要遮盖烧在终端里的旧模板条（绿竖条+双色标题+青边）
    bars = []
    for i, (a, b, title) in enumerate(STAGES):
        p = os.path.join(VIDEO, "min_bar_%d.png" % i)
        make_bar(p, title if SHOW_STAGE_BARS else None)
        bars.append((p, max(0.0, a - 0.25), b + 0.25))

    intro = os.path.join(VIDEO, "min_intro.png")
    outro = os.path.join(VIDEO, "min_outro.png")
    make_cover(intro, "intro")
    make_cover(outro, "outro")

    intro_mp4 = os.path.join(VIDEO, "min_intro.mp4")
    outro_mp4 = os.path.join(VIDEO, "min_outro.mp4")
    base_in = [FFMPEG, "-y", "-loop", "1", "-framerate", "12"]
    base_out = ["-vf", "format=yuv420p", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    run(base_in + ["-t", str(INTRO_SEC), "-i", intro] + base_out + [intro_mp4])
    run(base_in + ["-t", str(OUTRO_SEC), "-i", outro] + base_out + [outro_mp4])

    labeled = os.path.join(VIDEO, "min_labeled.mp4")
    if bars:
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
    else:
        # 纯终端裸奔：直接重编码，零 overlay
        cmd = [FFMPEG, "-y", "-i", EMBEDDED, "-r", "12", "-c:v", "libx264",
               "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", labeled]
    run(cmd)

    concat = os.path.join(VIDEO, "min_concat.txt")
    with open(concat, "w", encoding="utf-8") as fh:
        for p in (intro_mp4, labeled, outro_mp4):
            fh.write(f"file '{p.replace(chr(92), '/')}'\n")
    run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", concat,
         "-c", "copy", OUT])
    print("极简成片:", OUT, os.path.getsize(OUT), "bytes", flush=True)


if __name__ == "__main__":
    main()
