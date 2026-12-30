# -*- coding: utf-8 -*-
"""v0.3.0 可视化发布片（1920x1080）。

与旧版纯终端录屏不同：主体画面是真实运行的可视化 AI 电路工作台
（video/terminal_ui_raw.mp4，?demo=1 平滑光标真实点击、真实调接口），
其余章节用品牌信息卡片；配音为 edge-tts 神经网络语音。

用法：python video/make_visual_video.py
"""
from __future__ import annotations

import asyncio
import glob
import hashlib
import os
import re
import socket
import subprocess
import sys

import edge_tts
from PIL import Image, ImageDraw, ImageFont

# 部分网络环境到 speech.platform.bing.com 的 IPv6 路由不通（TLS 握手失败），
# 仅让 edge-tts 走 IPv4；若 IPv4 也不通则照常报错，不吞异常。
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


if os.environ.get("EPRJ3_TTS_FORCE_IPV4", "1") == "1":
    socket.getaddrinfo = _ipv4_getaddrinfo  # type: ignore[assignment]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO = os.path.join(ROOT, "video")
DOCS = os.path.join(ROOT, "docs")
OUT = os.path.join(DOCS, "demo-real-terminal.mp4")
RAW = os.path.join(VIDEO, "terminal_ui_raw.mp4")
VOICE = "zh-CN-YunxiNeural"
RATE = "+8%"
FPS = 24

_c = glob.glob(os.path.expandvars(
    r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\ffmpeg-*\bin\ffmpeg.exe"))
FFMPEG = _c[0] if _c else os.path.expandvars(r"%APPDATA%\bilibili\ffmpeg\ffmpeg.exe")
FFPROBE = FFMPEG.replace("ffmpeg.exe", "ffprobe.exe")

W, H = 1920, 1080
TOPBAR_H = 88
SUBBAR_H = 114
UI_H = H - SUBBAR_H  # 录屏占据字幕条上方的区域高度
F_BD = r"C:\Windows\Fonts\msyhbd.ttc"
F_RG = r"C:\Windows\Fonts\msyh.ttc"
F_MONO = r"C:\Windows\Fonts\consola.ttf"

BLUE = (37, 99, 235)
BLUE_L = (96, 165, 250)
NAVY = (11, 31, 58)
WHITE = (255, 255, 255)
INK = (20, 32, 52)
GRAY = (100, 116, 139)
PALE = (241, 245, 251)
LINE = (222, 230, 242)
GREEN = (22, 163, 74)
AMBER = (217, 119, 6)
RED = (220, 38, 38)

# 画面里工作台原始截图的裁切参数（与 record_ui_demo.py 保持一致）
RAW_W, RAW_H = 2556, 1500
CROP_Y = 34
CROP_W, CROP_H = 2556, 1438


def font(path: str, size: int):
    return ImageFont.truetype(path, size)


def text_w(d: ImageDraw.ImageDraw, txt: str, f) -> float:
    return d.textlength(txt, font=f)


def wrap_lines(d: ImageDraw.ImageDraw, txt: str, f, max_w: int) -> list[str]:
    lines, cur = [], ""
    for ch in txt:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        if text_w(d, cur + ch, f) > max_w and cur:
            # 英文/数字单词不从中间劈开：优先回退到最近的空格断行
            if (ch.isascii() and ch.isalnum() and cur[-1].isascii()
                    and (cur[-1].isalnum() or cur[-1] in "-_/")):
                sp = cur.rfind(" ")
                if sp > 0 and len(cur) - sp <= 24:
                    lines.append(cur[:sp])
                    cur = cur[sp + 1:] + ch
                    continue
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def draw_para(d, xy, txt, f, fill, max_w, lh):
    x, y = xy
    for ln in wrap_lines(d, txt, f, max_w):
        d.text((x, y), ln, font=f, fill=fill)
        y += lh
    return y


def logo(img: Image.Image, x=40, y=20, size=50):
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x, y, x + size, y + size], radius=14, fill=BLUE)
    f = font(F_BD, int(size * 0.56))
    tw = text_w(d, "E", f)
    d.text((x + (size - tw) / 2, y + size * 0.12), "E", font=f, fill=WHITE)


def topbar(img: Image.Image, chapter: str, tag: str):
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, TOPBAR_H], fill=WHITE)
    d.line([(0, TOPBAR_H - 2), (W, TOPBAR_H - 2)], fill=LINE, width=2)
    logo(img)
    d.text((104, 21), "eprj3-doctor", font=font(F_BD, 30), fill=INK)
    d.text((350, 24), chapter, font=font(F_RG, 26), fill=GRAY)
    ft = font(F_BD, 23)
    tw = int(text_w(d, tag, ft)) + 56
    x = W - 40 - tw
    d.rounded_rectangle([x, 20, W - 40, 68], radius=24, fill=BLUE)
    d.text((x + 28, 27), tag, font=ft, fill=WHITE)


def subbar_overlay(path: str, cue: str):
    """透明底的字幕条 PNG（用于叠在真实界面录屏底部）。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    y = H - SUBBAR_H
    d.rectangle([0, y, W, H], fill=(*NAVY, 255))
    d.rectangle([0, y, W, y + 4], fill=(*BLUE, 255))
    draw_cue(d, cue, y, alpha=255)
    img.save(path)


def draw_cue(d, cue: str, y: int, alpha: int = 255):
    f = font(F_BD, 36)
    lines = wrap_lines(d, cue, f, W - 180)
    if len(lines) > 2:
        lines = wrap_lines(d, cue, font(F_BD, 30), W - 140)[:2]
        f = font(F_BD, 30)
    if len(lines) == 1:
        tw = text_w(d, lines[0], f)
        d.text(((W - tw) / 2, y + (SUBBAR_H - 40) / 2), lines[0], font=f, fill=(255, 255, 255, alpha))
    else:
        for i, ln in enumerate(lines[:2]):
            tw = text_w(d, ln, f)
            d.text(((W - tw) / 2, y + 14 + i * 48), ln, font=f, fill=(255, 255, 255, alpha))


def slide_base(chapter: str, tag: str, cue: str) -> Image.Image:
    img = Image.new("RGB", (W, H), PALE)
    topbar(img, chapter, tag)
    d = ImageDraw.Draw(img)
    y = H - SUBBAR_H
    d.rectangle([0, y, W, H], fill=NAVY)
    d.rectangle([0, y, W, y + 4], fill=BLUE)
    draw_cue(d, cue, y)
    return img


def draw_title(d, text, y, size=58, fill=INK, x=80):
    d.text((x, y), text, font=font(F_BD, size), fill=fill)


def pill(d, x, y, text, bg=WHITE, fg=INK, border=LINE, size=24, h=48, pad=22):
    f = font(F_BD, size)
    w = int(text_w(d, text, f)) + pad * 2
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=bg, outline=border, width=2)
    d.text((x + pad, y + (h - size - 6) / 2), text, font=f, fill=fg)
    return x + w


def check_icon(d, cx, cy, r=22, color=GREEN):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)
    d.line([(cx - r * 0.42, cy + r * 0.02), (cx - r * 0.08, cy + r * 0.36),
            (cx + r * 0.48, cy - r * 0.32)], fill=WHITE, width=max(3, r // 5), joint="curve")


# ---------------------------------------------------------------- 信息卡片
def slide_hero(cue: str) -> Image.Image:
    img = slide_base("开场 · 项目介绍", "项目介绍", cue)
    d = ImageDraw.Draw(img)
    # 右侧蓝色示意板
    d.rounded_rectangle([1180, 150, 1860, 900], radius=34, fill=BLUE)
    d.rounded_rectangle([1180, 150, 1860, 900], radius=34, outline=(*BLUE_L,), width=2)
    # 装饰电路：三块器件卡片 + 连线 + 网络标签
    nodes = [(1290, 250, "C1", "C14663", WHITE), (1290, 400, "R1", "C21190", WHITE),
             (1290, 550, "D1", "C2286", WHITE), (1290, 700, "J1", "C2908600", WHITE)]
    for i, (x, y, des, lc, col) in enumerate(nodes):
        d.rounded_rectangle([x, y, x + 250, y + 96], radius=18, fill=col)
        d.text((x + 26, y + 10), des, font=font(F_BD, 40), fill=INK)
        d.text((x + 26, y + 58), lc, font=font(F_RG, 22), fill=GRAY)
    d.line([(1290, 298), (1210, 298)], fill=(*BLUE_L,), width=6)
    d.rounded_rectangle([1640, 272, 1800, 328], radius=14, fill=(*NAVY,))
    d.text((1664, 282), "VCC", font=font(F_BD, 30), fill=WHITE)
    d.rounded_rectangle([1640, 422, 1800, 478], radius=14, fill=GREEN)
    d.text((1656, 432), "LED_A", font=font(F_BD, 30), fill=WHITE)
    d.rounded_rectangle([1640, 572, 1800, 628], radius=14, fill=AMBER)
    d.text((1664, 582), "GND", font=font(F_BD, 30), fill=WHITE)
    d.text((1206, 832), "真实 .eprj3 工程 · 4 器件 / 8 导线 / 网表 0 不一致",
           font=font(F_RG, 24), fill=(219, 234, 254))

    d.text((80, 175), "eprj3-doctor", font=font(F_BD, 118), fill=INK)
    d.text((84, 330), "嘉立创EDA 工程体检 + AI 画电路", font=font(F_BD, 62), fill=BLUE)
    d.text((84, 440), "下单前查错，一句话生成真实电路工程", font=font(F_RG, 36), fill=GRAY)
    x = 84
    for t in ("真实运行 · 无 mock", "零第三方依赖", "开源可复现"):
        x = pill(d, x, 540, t, size=26, h=56, pad=26) + 16
    d.rounded_rectangle([84, 650, 980, 730], radius=40, fill=NAVY)
    d.text((122, 668), "github.com/hongls68/eprj3-doctor", font=font(F_MONO, 30), fill=WHITE)
    x = 84
    for t in ("294 真实器件", "97 健康分", "125 单元测试"):
        x = pill(d, x, 800, t, bg=WHITE, fg=BLUE, border=(191, 219, 254), size=26, h=56, pad=24) + 14
    return img


def slide_pain(cue: str) -> Image.Image:
    img = slide_base("痛点 · 下单前的三类高频事故", "使用场景", cue)
    d = ImageDraw.Draw(img)
    draw_title(d, "下单前，最容易踩的三类坑", 128)
    d.text((84, 208), "不是电路画错，而是工程数据层的低级错误 —— 人工核查又慢又容易漏",
           font=font(F_RG, 30), fill=GRAY)
    cards = [
        ("01", "BOM 缺立创编号", "C1、U1 没有立创编号，\n贴片下单直接卡住", RED),
        ("02", "位号重复", "R1 出现两次，\nBOM 与位号表对不上", AMBER),
        ("03", "网表悬空", "NC_PIN 网络只剩一个引脚，\n连到板上就是空焊", BLUE),
    ]
    for i, (num, title, body, col) in enumerate(cards):
        x = 80 + i * 600
        d.rounded_rectangle([x, 290, x + 560, 640], radius=24, fill=WHITE, outline=LINE, width=2)
        d.rounded_rectangle([x + 30, 320, x + 130, 384], radius=16, fill=col)
        d.text((x + 48, 330), num, font=font(F_BD, 34), fill=WHITE)
        d.text((x + 30, 420), title, font=font(F_BD, 46), fill=INK)
        draw_para(d, (x + 30, 500), body, font(F_RG, 27), GRAY, 490, 42)
    d.rounded_rectangle([80, 700, 1840, 790], radius=22, fill=WHITE, outline=(254, 202, 202), width=2)
    d.ellipse([110, 726, 150, 766], fill=RED)
    d.text((122, 730), "!", font=font(F_BD, 26), fill=WHITE)
    d.text((170, 726), "真实坏工程体检：3 个错误 + 1 个警告 · 健康分 51 · 退出码 1",
           font=font(F_BD, 32), fill=INK)
    d.text((80, 830), "一条命令，或打开可视化工作台点一下，问题逐条列出并给出修复动作",
           font=font(F_RG, 27), fill=GRAY)
    return img


def slide_metrics(cue: str) -> Image.Image:
    img = slide_base("真实数据 · 官方四层板与真实导出", "真实数据", cue)
    d = ImageDraw.Draw(img)
    draw_title(d, "真实工程 · 真实导出，不伪造绿灯", 128)
    d.text((84, 208), "用嘉立创官方教程四层板工程实测：294 器件、756 条连线",
           font=font(F_RG, 30), fill=GRAY)
    stats = [("294", "", "真实器件解析"), ("756", "", "静态解析连线"),
             ("97", "/100", "工程健康分"), ("125", "", "单元测试全通过")]
    for i, (v, u, lb) in enumerate(stats):
        x = 80 + i * 448
        d.rounded_rectangle([x, 280, x + 416, 464], radius=24, fill=WHITE, outline=LINE, width=2)
        d.text((x + 30, 310), v, font=font(F_BD, 82), fill=BLUE)
        if u:
            d.text((x + 30 + text_w(d, v, font(F_BD, 82)) + 6, 356), u, font=font(F_BD, 30), fill=GRAY)
        d.text((x + 32, 404), lb, font=font(F_RG, 26), fill=GRAY)
    rows = [
        ("CLI 真实导出", "含立创编号的 BOM · 约 1MB 网表 · 原理图 DRC · PCB DRC"),
        ("如实检出", "2 处真实 DRC 违规 · 1 类网表不一致（不伪装全绿）"),
        ("数据来源", "tests/fixtures/real_project · docs/live_export/ 可逐份核对"),
    ]
    for i, (k, v) in enumerate(rows):
        y = 510 + i * 110
        d.rounded_rectangle([80, y, 1840, y + 88], radius=20, fill=WHITE, outline=LINE, width=2)
        check_icon(d, 126, y + 44, 20)
        d.text((170, y + 24), k, font=font(F_BD, 30), fill=INK)
        d.text((410, y + 25), v, font=font(F_RG, 28), fill=GRAY)
    d.text((84, 856), "同一套代码，既能在终端跑，也能在浏览器工作台里可视化操作",
           font=font(F_RG, 27), fill=GRAY)
    return img


def slide_compat(cue: str) -> Image.Image:
    img = slide_base("兼容性 · 多厂商同任务实测", "模型兼容性", cue)
    d = ImageDraw.Draw(img)
    draw_title(d, "多厂商兼容 · 官方口径同任务实测", 128)
    d.text((84, 208), "同一作品版本、同一句需求、同一组样例，模型可自由切换",
           font=font(F_RG, 30), fill=GRAY)
    vendors = [
        ("DeepSeek", "deepseek-chat", "3.05s · 404/268 tokens", "任务 A 实测通过"),
        ("通义千问", "qwen-plus", "5.64s · 439/232 tokens", "任务 A 实测通过"),
        ("Kimi", "kimi-k3", "12.77s · 468/518 tokens", "任务 A 实测通过"),
    ]
    for i, (name, model, meta, status) in enumerate(vendors):
        x = 80 + i * 600
        d.rounded_rectangle([x, 286, x + 560, 500], radius=24, fill=WHITE, outline=LINE, width=2)
        d.ellipse([x + 34, 322, x + 60, 348], fill=GREEN)
        d.text((x + 76, 314), name, font=font(F_BD, 42), fill=INK)
        d.text((x + 34, 384), model, font=font(F_MONO, 27), fill=BLUE)
        d.text((x + 34, 430), meta, font=font(F_RG, 26), fill=GRAY)
        d.text((x + 350, 430), status, font=font(F_BD, 24), fill=GREEN)
    d.rounded_rectangle([80, 536, 1840, 676], radius=24, fill=WHITE, outline=(191, 219, 254), width=2)
    d.rounded_rectangle([110, 566, 350, 646], radius=18, fill=BLUE)
    d.text((136, 586), "任务 B · AI 画板", font=font(F_BD, 28), fill=WHITE)
    d.text((384, 560), "DeepSeek deepseek-flash（响应 model 字段）", font=font(F_BD, 32), fill=INK)
    d.text((384, 612), "4 器件 · 8 导线 · 8 网络标签 · 网表逐引脚 0 不一致 · 健康分 97",
           font=font(F_RG, 28), fill=GRAY)
    check_icon(d, 126, 764, 22)
    d.text((170, 742), "验证记录含：模型名称与版本 · 测试样例 · 预期结果 · 运行命令 · 耗时 / tokens",
           font=font(F_RG, 29), fill=INK)
    d.text((170, 800), "未配置 Key 的厂商如实标注「未实测」，不编造通过结果",
           font=font(F_RG, 27), fill=GRAY)
    return img


def slide_limits(cue: str) -> Image.Image:
    img = slide_base("边界 · 现有限制与复现方法", "开源交付", cue)
    d = ImageDraw.Draw(img)
    draw_title(d, "现有限制如实说明 · 三十秒可复现", 128)
    # 左：限制
    d.rounded_rectangle([80, 240, 920, 800], radius=24, fill=WHITE, outline=LINE, width=2)
    d.rounded_rectangle([116, 276, 330, 332], radius=16, fill=AMBER)
    d.text((140, 286), "现有限制", font=font(F_BD, 28), fill=WHITE)
    limits = [
        "AI 生成的原理图仍需在嘉立创EDA中人工核对网表后再下单",
        "CLI 不支持 SPICE、电磁与热仿真；3D 光追需手动",
        "PCB 自动布局布线与 Gerber 导出不在本版本范围内",
    ]
    y = 366
    for t in limits:
        d.ellipse([124, y + 12, 140, y + 28], fill=AMBER)
        y = draw_para(d, (164, y), t, font(F_RG, 29), INK, 700, 46) + 26
    # 右：复现
    d.rounded_rectangle([980, 240, 1840, 800], radius=24, fill=WHITE, outline=LINE, width=2)
    d.rounded_rectangle([1016, 276, 1230, 332], radius=16, fill=GREEN)
    d.text((1040, 286), "快速复现", font=font(F_BD, 28), fill=WHITE)
    cmds = [
        ("git clone https://github.com/hongls68/eprj3-doctor", "克隆公开仓库，零第三方依赖"),
        ("python -m eprj3_doctor webui", "打开可视化工作台，选模型 → 生成 → 落图"),
        ("python -m unittest discover -s tests -t .", "125 个测试全通过"),
    ]
    y = 370
    for cmd, note in cmds:
        d.rounded_rectangle([1016, y, 1804, y + 54], radius=12, fill=NAVY)
        d.text((1036, y + 10), cmd, font=font(F_MONO, 22), fill=WHITE)
        d.text((1020, y + 68), note, font=font(F_RG, 24), fill=GRAY)
        y += 140
    d.text((84, 850), "GitHub Actions：ruff / mypy + Ubuntu / Windows × Python 3.9 / 3.11 / 3.13 自动复跑",
           font=font(F_RG, 27), fill=GRAY)
    return img


def slide_outro(cue: str) -> Image.Image:
    img = slide_base("片尾 · 开源交付", "欢迎复现", cue)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([80, 190, 1840, 900], radius=34, fill=BLUE)
    d.text((150, 270), "实测完成 · 开源交付", font=font(F_BD, 96), fill=WHITE)
    d.text((154, 420), "工程体检  ·  CLI 真实导出  ·  AI 解读  ·  AI 画电路", font=font(F_RG, 42), fill=(219, 234, 254))
    d.rounded_rectangle([150, 540, 1200, 630], radius=45, fill=NAVY)
    d.text((194, 560), "github.com/hongls68/eprj3-doctor", font=font(F_MONO, 36), fill=WHITE)
    x = 150
    for t in ("#嘉立创EDA AI生态热身赛", "工具生态赛道", "v0.3.0"):
        x = pill(d, x, 700, t, bg=WHITE, fg=BLUE, border=WHITE, size=30, h=62, pad=30) + 18
    d.text((150, 812), "全程真实运行，无 mock、无预设结果 · 欢迎 Star 与复现", font=font(F_RG, 32), fill=(219, 234, 254))
    return img


# ---------------------------------------------------------------- 场景表
def ui_ranges() -> dict[str, float]:
    marks: dict[str, float] = {}
    stage = os.path.join(VIDEO, "ui_stage.txt")
    with open(stage, encoding="utf-8") as fh:
        for line in fh:
            p = line.strip().split(None, 1)
            if len(p) == 2:
                marks[p[1]] = float(p[0])
    with open(os.path.join(VIDEO, "rec_ui_start.txt"), encoding="utf-8") as fh:
        rec0 = float(fh.read().strip())
    return {k: v - rec0 for k, v in marks.items()}


def build_ui_clip(src_ranges: list[tuple[float, float]], dur: float, cue: str,
                  out: str, voice: str) -> None:
    """真实界面录屏：多段裁切 → 变速填满配音时长 → 嵌入字幕条上方，叠底部字幕条。"""
    raw_dur = probe(RAW)
    fixed: list[tuple[float, float]] = []
    for a, b in src_ranges:
        a = max(0.0, a)
        b = min(b, raw_dur - 0.05)
        if b - a > 0.3:
            fixed.append((a, b))
    src_ranges = fixed
    total = sum(b - a for a, b in src_ranges)
    factor = max(0.6, min(2.4, dur / max(0.1, total)))
    overlay = out + ".png"
    subbar_overlay(overlay, cue)
    inputs, filters, labels = [], [], []
    for i, (a, b) in enumerate(src_ranges):
        inputs += ["-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", RAW]
        # 录屏完整放进字幕条上方 1920x966 区域（等比缩放 + 浅色留白），不遮挡关键证据
        filters.append(
            f"[{i}:v]crop={CROP_W}:{CROP_H}:0:{CROP_Y},scale=-2:{UI_H}:flags=lanczos,"
            f"pad={W}:{UI_H}:(ow-iw)/2:0:color=0xF1F5FB,"
            f"setpts={factor:.4f}*PTS,fps={FPS},setsar=1[v{i}]")
        labels.append(f"[v{i}]")
    n = len(labels)
    ov_idx = n          # 0..n-1 是各段录屏，接着是字幕条 PNG
    voice_idx = n + 1   # 最后是配音
    if n == 1:
        chain = ";".join(filters)
        base = "[v0]"
    else:
        chain = ";".join(filters) + ";" + "".join(labels) + f"concat=n={n}:v=1:a=0[cat]"
        base = "[cat]"
    fc = (chain + f";[{ov_idx}:v]format=rgba[ov];{base}pad={W}:{H}:0:0:color=0xF1F5FB[pb];"
          f"[pb][ov]overlay=0:0,format=yuv420p[out]")
    cmd = [FFMPEG, "-y", "-v", "error", *inputs, "-i", overlay,
           "-i", voice, "-filter_complex", fc, "-map", "[out]", "-map", f"{voice_idx}:a",
           "-t", f"{dur:.2f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "20", "-pix_fmt", "yuv420p",
           "-af", f"volume=4dB,apad,atrim=0:{dur:.2f}", "-ar", "48000", "-ac", "2",
           "-c:a", "aac", "-b:a", "160k", out]
    subprocess.run(cmd, check=True)


def build_slide_clip(img: Image.Image, dur: float, voice: str, out: str) -> None:
    png = out + ".png"
    img.save(png)
    cmd = [FFMPEG, "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", png,
           "-i", voice, "-t", f"{dur:.2f}",
           "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p",
           "-af", f"volume=4dB,apad,atrim=0:{dur:.2f}", "-ar", "48000", "-ac", "2",
           "-c:a", "aac", "-b:a", "160k", out]
    subprocess.run(cmd, check=True)


async def synth(text: str, path: str) -> None:
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(path)


def tts_cached(text: str, i: int) -> str:
    key = hashlib.sha1(f"{VOICE}|{RATE}|{text}".encode()).hexdigest()[:12]
    path = os.path.join(VIDEO, f"vis_v{i}_{key}.mp3")
    stamp = path + ".key"
    if os.path.exists(path) and os.path.exists(stamp) and open(stamp).read().strip() == key:
        return path
    asyncio.run(synth(text, path))
    with open(stamp, "w") as fh:
        fh.write(key)
    return path


def probe(path: str) -> float:
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", r.stderr)
    if not m:
        raise RuntimeError(f"无法取时长: {path}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def main() -> int:
    m = ui_ranges()
    SCENES = [
        dict(kind="slide", make=slide_hero, chapter="开场",
             voice="我做了一个开源工具，eprj3-doctor。它能在嘉立创EDA里给工程做体检，还能用 AI 直接画电路。"),
        dict(kind="slide", make=slide_pain, chapter="痛点",
             voice="下单前最容易踩的坑，往往不是电路画错，而是 BOM 缺立创编号、位号重复、网表悬空。人工核查又慢又容易漏。"),
        dict(kind="ui", chapter="AI工作台 · 选模型",
             ranges=[(max(0.0, m["start"] - 0.5), m["model"] + 0.8)],
             voice="打开可视化工作台，五家主流大模型可以随手切换：DeepSeek、通义千问、Kimi、智谱和豆包，同一句需求就能横向对比。"),
        dict(kind="ui", chapter="AI工作台 · 生成与校验",
             ranges=[(m["model"] + 0.3, m["draw_done"] + 4.2)],
             voice="输入一句自然语言需求，模型只输出结构化电路 JSON。能不能落图，由本地确定性校验器守门：坐标、重叠、短路、引脚几何逐项检查。"),
        dict(kind="ui", chapter="AI工作台 · 真实落图与网表核对",
             ranges=[(m["draw_done"] + 4.5, m["draw_done"] + 4.5 + 4.6),
                     (m["write_done"] - 3.4, m["write_done"] + 4.2)],
             voice="点击写入，官方源数据 API 在新建工程里放置真实立创器件、连线和网络标签；关闭会话后直接读磁盘，再重开导出网表逐引脚核对，八个引脚零不一致。"),
        dict(kind="slide", make=slide_metrics, chapter="真实数据",
             voice="它也能给真实工程做体检：官方四层板工程，二百九十四个器件、七百五十六条连线，导出 BOM、约一兆网表和 DRC 报告，健康分九十七。"),
        dict(kind="slide", make=slide_compat, chapter="模型兼容",
             voice="模型兼容性按官方口径实测记录：同一任务、同一版本，DeepSeek、通义千问、Kimi 都已跑通，耗时和 tokens 一并开源。"),
        dict(kind="slide", make=slide_limits, chapter="限制与复现",
             voice="现有限制如实说明：AI 生成的原理图，仍需在嘉立创EDA里人工核对网表后再下单；SPICE、电磁与热仿真不在 CLI 能力范围内。"),
        dict(kind="slide", make=slide_outro, chapter="片尾",
             voice="一百二十五个测试全部通过，多版本矩阵自动复跑；代码、验收表和验证记录均在公开仓库，欢迎复现关注。"),
    ]
    clips: list[str] = []
    for i, sc in enumerate(SCENES):
        mp3 = tts_cached(sc["voice"], i)
        dur = probe(mp3) + 0.55
        out = os.path.join(VIDEO, f"vis_scene_{i}.mp4")
        if sc["kind"] == "slide":
            img = sc["make"](sc["voice"])
            build_slide_clip(img, dur, mp3, out)
        else:
            build_ui_clip(sc["ranges"], dur, sc["voice"], out, mp3)
        print(f"scene {i} [{{'slide' if sc['kind']=='slide' else 'ui'}}] {dur:.1f}s", flush=True)
        clips.append(out)

    concat = os.path.join(VIDEO, "vis_concat.txt")
    with open(concat, "w", encoding="utf-8") as fh:
        for p in clips:
            fh.write(f"file '{p.replace(os.sep, '/')}'\n")
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", concat, "-c", "copy", "-movflags", "+faststart", OUT], check=True)
    print(f"成片: {OUT} {os.path.getsize(OUT)} bytes {probe(OUT):.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
