#!/usr/bin/env python3
"""生成演示视频分镜卡片（1920x1080 PNG）。

无需 ffmpeg，仅用 Pillow。生成的卡片可直接作为视频素材导入剪映/OBS，
配合 video/录制脚本.md 的口播稿录制成片。

用法：
    python video/make_slides.py
输出：
    video/slides/slide_1.png ... slide_7.png
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
OUT = Path(__file__).resolve().parent / "slides"
OUT.mkdir(parents=True, exist_ok=True)

# 配色（深色科技风）
BG = (16, 22, 34)
PANEL = (26, 34, 51)
ACCENT = (0, 200, 160)
TEXT = (230, 238, 248)
SUB = (150, 168, 190)
CODE_BG = (10, 14, 22)
CODE_TEXT = (120, 230, 190)
ERR = (255, 110, 110)
WARN = (255, 190, 80)
TOPIC = "#嘉立创EDA AI生态热身赛"

# 字体候选（Windows 中文）
FONT_REGULAR_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc",   # 微软雅黑
    "C:/Windows/Fonts/simhei.ttf", # 黑体
]
FONT_MONO_CANDIDATES = [
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/cour.ttf",
]


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


F_TITLE = load_font(FONT_REGULAR_CANDIDATES, 64)
F_HEAD = load_font(FONT_REGULAR_CANDIDATES, 40)
F_BODY = load_font(FONT_REGULAR_CANDIDATES, 30)
F_SMALL = load_font(FONT_REGULAR_CANDIDATES, 22)
F_CODE = load_font(FONT_MONO_CANDIDATES, 26)
F_TOPIC = load_font(FONT_REGULAR_CANDIDATES, 24)

SLIDES = [
    {
        "no": 1,
        "title": "eprj3-doctor",
        "subtitle": "嘉立创EDA 工程体检助手",
        "bullets": [
            "下单前，先给工程做次体检",
            "揪出三类高频工程事故：工程损坏 / BOM缺陷 / 网表悬空",
            "静态扫描 + lceda-pro CLI 真实接入",
        ],
        "code": None,
        "footer": "痛点 · 使用场景",
    },
    {
        "no": 2,
        "title": "安装自检",
        "subtitle": "零依赖，clone 即跑",
        "bullets": [
            "纯 Python 标准库，无需 pip install",
            "selftest：好工程通过 / 坏工程拦截",
        ],
        "code": "python -m eprj3_doctor --version\npython -m eprj3_doctor selftest\n\n>> SELFTEST OK",
        "footer": "安装 · 验证",
    },
    {
        "no": 3,
        "title": "核心场景：体检坏工程",
        "subtitle": "真实问题，逐条检出",
        "bullets": [
            "BOM 缺立创编号 → 贴片缺料",
            "位号重复 → 贴装错件",
            "网表单引脚 → 漏连",
        ],
        "code": "python -m eprj3_doctor check \\\n  tests/fixtures/bad_bom_project\n\nERROR=3  WARNING=1   health=51/100\n[BOM] BOM_DUPLICATE_REF [R1]\n[NETLIST] NET_SINGLE_PIN [NC_PIN]",
        "footer": "真实操作 · 问题检出 [重点]",
    },
    {
        "no": 4,
        "title": "好工程对照 + CI 接入",
        "subtitle": "结论清晰，可机读",
        "bullets": [
            "干净工程：结论通过 / 健康分 100 / 零错误",
            "JSON 报告便于接入 CI 自动化门禁",
        ],
        "code": "python -m eprj3_doctor check \\\n  tests/fixtures/good_project \\\n  -f json -o report.json\n\npassed = true | health = 100 | errors = 0",
        "footer": "完成情况",
    },
    {
        "no": 5,
        "title": "真实接入 EDA（核心加分）",
        "subtitle": "lceda-pro CLI 完整调用链",
        "bullets": [
            "doctor → open → invoke → session close",
            "invoke 执行 getBomFile / getNetlistFile / Drc.check",
            "导出数据与工程静态文件做一致性校验",
        ],
        "code": "python -m eprj3_doctor probe\npython -m eprj3_doctor live \\\n  \"D:/work/prompt-badge/prompt-badge.eprj3\" \\\n  -f json --report-out live_report.json\n\n>> CONS_BOM_MATCH / CONS_DRC_PASS",
        "footer": "真实接入 · 差异化 [重点]",
    },
    {
        "no": 6,
        "title": "异常处理演示",
        "subtitle": "损坏工程提前拦截",
        "bullets": [
            "空 .eprj3 入口 → 文件损坏",
            "缺 sch / pcb 数据 → 工程不完整",
            "避免交付即翻车",
        ],
        "code": "python -m eprj3_doctor check \\\n  tests/fixtures/broken_project\n\n[INTEGRITY] INT_EMPTY_FILE [empty.eprj3]\n[INTEGRITY] INT_NO_SCHEMATIC\n[INTEGRITY] INT_NO_PCB",
        "footer": "异常处理",
    },
    {
        "no": 7,
        "title": "工程规范与复现",
        "subtitle": "开源 · 连续 · 可验证",
        "bullets": [
            "从启动起连续真实的 Git 提交记录",
            "30 个测试案例全部通过",
            "中文 README + 目标验收表 + 完整测试",
        ],
        "code": "git log --oneline --reverse\npython -m unittest discover -s tests -t .\n\nRan 30 tests ... OK\nSELFTEST OK",
        "footer": "完成情况 · 复现",
    },
]


def draw_slide(slide: dict) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # 顶部装饰条
    d.rectangle([0, 0, W, 12], fill=ACCENT)

    # 话题（右上角）
    tw = d.textlength(TOPIC, font=F_TOPIC)
    d.text((W - tw - 60, 40), TOPIC, font=F_TOPIC, fill=ACCENT)

    # 分镜编号
    d.text((60, 34), f"0{slide['no']} / 07", font=F_SMALL, fill=SUB)

    # 标题
    d.text((60, 96), slide["title"], font=F_TITLE, fill=TEXT)
    # 副标题
    d.text((64, 178), slide["subtitle"], font=F_HEAD, fill=ACCENT)

    # 要点
    y = 250
    for b in slide["bullets"]:
        d.ellipse([66, y + 10, 80, y + 24], fill=ACCENT)
        d.text((100, y), b, font=F_BODY, fill=TEXT)
        y += 54

    # 代码面板
    if slide["code"]:
        panel_top = max(y + 20, 470)
        d.rounded_rectangle(
            [60, panel_top, W - 60, H - 120], radius=16,
            fill=CODE_BG, outline=PANEL, width=2,
        )
        cy = panel_top + 28
        for line in slide["code"].split("\n"):
            color = CODE_TEXT
            if "ERROR=" in line or "INT_" in line or "BOM_" in line or "NETLIST" in line or "FAIL" in line:
                color = ERR
            elif "WARN" in line or "健康分" in line:
                color = WARN
            d.text((96, cy), line, font=F_CODE, fill=color)
            cy += 40

    # 底部
    d.text((60, H - 74), "eprj3-doctor · 嘉立创EDA AI生态热身赛", font=F_SMALL, fill=SUB)
    fw = d.textlength(slide["footer"], font=F_SMALL)
    d.text((W - fw - 60, H - 74), slide["footer"], font=F_SMALL, fill=ACCENT)
    return img


def main() -> None:
    for slide in SLIDES:
        img = draw_slide(slide)
        path = OUT / f"slide_{slide['no']}.png"
        img.save(path)
        print(f"saved {path}")


if __name__ == "__main__":
    main()
